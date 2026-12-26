<p align="left">
  <img src="plugin/assets/circuit-logo.png" width="96" height="96" alt="CIRCUIT Logo" />
</p>

# CIRCUIT

> **A tool that connects web agents to local IDEs.**

**CIRCUIT** is a connectivity and orchestration layer that enables cloud-based AI agents (such as ChatGPT Web, Claude Web, Perplexity Web, Gemini Enterprise, and Meta Muse) to securely interact with locally hosted development environments, engineering tools, and developer workflows through the **Model Context Protocol (MCP)**.

It combines multi-transport MCP connectivity (local **STDIO** + **Streamable HTTP `/mcp`** + **OpenAI Secure MCP Tunnel** + **OAuth 2.1 HTTPS gateway**) with a local-first, persistent **SurrealDB** engineering context store so decisions, specifications, handoffs, tests, and audit trails stay synchronized across every agent and IDE — without exposing your database to the internet.

**Repository:** [github.com/callmetechnophile/circuit](https://github.com/callmetechnophile/circuit)  
*(Formerly developed under `callmetechnophile/circuits` and **ECB / Engineering Context Bridge**; legacy technical identifiers are preserved for compatibility — see [`docs/rebranding-audit.md`](docs/rebranding-audit.md).)*

---

## Architecture Overview

```mermaid
flowchart LR
    subgraph Web["Cloud & Web AI Agents"]
        CG["ChatGPT Web"]
        CL["Claude Web"]
        PX["Perplexity / Muse / Gemini Enterprise"]
    end

    subgraph Edge["Outbound-Only Secure Ingress"]
        OAI["OpenAI Secure MCP Tunnel\n(outbound HTTPS:443)"]
        CF["Cloudflare HTTPS Tunnel\n+ OAuth 2.1 /mcp-only Gateway (127.0.0.1:8050)"]
    end

    subgraph Local["Local Workstation (Loopback Only)"]
        AG["Antigravity / Local IDEs\n(STDIO MCP)"]
        API["CIRCUIT FastAPI + MCP Server\n(127.0.0.1:8000 /mcp, 37 tools)"]
        UI["Offline Connections UI\n(GET /connections)"]
        DB["Local Persistent SurrealDB 2.7.0\n(rocksdb://, 127.0.0.1:8010)"]
    end

    CG --> OAI --> API
    CL --> CF --> API
    PX --> CF
    AG --> API
    UI --> API
    API --> DB
```

### Core Technologies
- **Model Context Protocol (`mcp==1.30.0`, `FastMCP`)**
- **Local STDIO transport** (Antigravity / local IDEs, works 100% offline)
- **Streamable HTTP transport (`/mcp`)** (shared gateway, zero duplicated business logic)
- **OpenAI Secure MCP Tunnel (`openai/tunnel-client` `v0.0.23`)**
- **Minimal OAuth 2.1 + `/mcp`-only public facade (`apps/api/oauth_gateway.py`)** (PKCE `S256`, RFC 7591 DCR, RFC 9728 / RFC 8414 metadata; hides `/api/v1/*`, `/docs`, `/connections`)
- **Persistent local SurrealDB 2.7.0 (`rocksdb://`, loopback `127.0.0.1:8010`)**
- **Encrypted Google Drive backup & isolated restore (`ecb/backup/`, AES-256-GCM)**

---

## Verified Platform Support

| Platform | Transport / Auth | Status |
|---|---|---|
| **Antigravity (Local IDE)** | Local STDIO MCP | **FUNCTIONALLY_VERIFIED** (offline & cross-transport parity) |
| **ChatGPT Web** | OpenAI Secure MCP Tunnel (`CIRCUIT`) | **FUNCTIONALLY_VERIFIED** (M7 live acceptance G1–G8 PASS) |
| **Claude Web** | Cloudflare HTTPS + OAuth 2.1 DCR/PKCE `S256` | **FUNCTIONALLY_VERIFIED** (live cross-AI handoff verified) |
| **Generic Streamable HTTP** | Streamable HTTP + Bearer API key | **FUNCTIONALLY_VERIFIED** (local + verifier) |
| **Gemini Enterprise / Team** | Streamable HTTP only + OAuth 2.0 / DCR+PKCE | **FUNCTIONALLY_VERIFIED** (One-Click OAuth + live `project_list`) |
| **Perplexity Web** | Streamable HTTP + OAuth 2.1 / API key | **CONFIGURATION_GENERATED** |
| **Meta Muse** | Streamable HTTP + OAuth 2.1 / Vault Bearer | **CONFIGURATION_GENERATED** |
| **Gemini Web (Consumer)** | Not supported by vendor | **UNSUPPORTED** |

Full matrix: [`ecb/m8-platform-compatibility-matrix.md`](ecb/m8-platform-compatibility-matrix.md).

---

## Installation & Distribution

- **Perplexity Computer:** Upload `circuit-perplexity-plugin-v0.1.0.zip` (built via `python scripts/package_plugin.py --out-dir dist`) or point repository discovery at [`.agents/plugins/marketplace.json`](.agents/plugins/marketplace.json). Requires remote HTTPS `/mcp` (`apps/api/oauth_gateway.py` behind an outbound tunnel — never exposes local DB/IDE ports).
- **Antigravity / Claude Code / Cursor / VS Code:**
  ```powershell
  # Windows (PowerShell) — dry run first, creates backups, preserves other MCP servers
  .\install\install.ps1 install -DryRun
  .\install\install.ps1 install -Clients "antigravity,claude-code,cursor,vscode"
  ```
  ```bash
  # macOS / Linux
  sh install/install.sh install --dry-run
  sh install/install.sh install --clients antigravity,claude-code,cursor,vscode
  ```
- **Generic MCP clients:** See [`integrations/generic-mcp/mcp.json`](integrations/generic-mcp/mcp.json) and the offline UI at `http://127.0.0.1:8000/connections`.
- **Full guide & compatibility matrix:** [`docs/installation/README.md`](docs/installation/README.md) · [`docs/installation/architecture-audit.md`](docs/installation/architecture-audit.md)

## Quickstart

1. **Install dependencies** (Python `>=3.11`):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip install -e ".[dev]"
   ```
2. **Start local persistent SurrealDB** on `127.0.0.1:8010` (RocksDB volume `ecb-surreal-local-vol`, see [`docs/setup.md`](docs/setup.md)).
3. **Start the CIRCUIT API & Streamable HTTP MCP server** (`127.0.0.1:8000`):
   ```powershell
   .\.venv\Scripts\python.exe -m apps.api.main
   ```
4. **Open the offline copy-paste connections UI:** `http://127.0.0.1:8000/connections`
5. **Run tests & checks:**
   ```powershell
   .\.venv\Scripts\pytest.exe -v
   .\.venv\Scripts\ruff.exe check ecb adapters apps contracts scripts tests
   .\.venv\Scripts\mypy.exe ecb adapters apps contracts scripts
   ```

---

## Documentation

- **Rebranding & legacy compatibility audit:** [`docs/rebranding-audit.md`](docs/rebranding-audit.md)
- **Architecture:** [`docs/architecture.md`](docs/architecture.md)
- **Data model & setup:** [`docs/data-model.md`](docs/data-model.md), [`docs/setup.md`](docs/setup.md)
- **MCP server & HTTP API:** [`docs/mcp-and-api.md`](docs/mcp-and-api.md)
- **Backup & recovery:** [`docs/backup-and-recovery.md`](docs/backup-and-recovery.md)
- **Security model:** [`docs/security.md`](docs/security.md)
- **Operations:** [`docs/operations.md`](docs/operations.md)
- **OpenAI Secure MCP Tunnel:** [`deployment/tunnel/README.md`](deployment/tunnel/README.md), [`ecb/m7-operations-runbook.md`](ecb/m7-operations-runbook.md)
- **Universal AI Platform Endpoint Generator (M8):** [`ecb/m8-universal-mcp-spec.md`](ecb/m8-universal-mcp-spec.md), [`ecb/m8-endpoint-generation-guide.md`](ecb/m8-endpoint-generation-guide.md), [`ecb/m8-implementation-report.md`](ecb/m8-implementation-report.md)
- **Historical engineering records (preserved):** [`ecb/BUILD.md`](ecb/BUILD.md), [`ecb/output-v1.md`](ecb/output-v1.md)–[`ecb/output-v6.md`](ecb/output-v6.md), [`ecb/migration-surrealdb-report.md`](ecb/migration-surrealdb-report.md), [`ecb/migration-local-surrealdb-report.md`](ecb/migration-local-surrealdb-report.md), [`ecb/m7-live-acceptance-report.md`](ecb/m7-live-acceptance-report.md)
