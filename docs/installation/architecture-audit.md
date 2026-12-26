# CIRCUIT Installation & Distribution Architecture Audit

## Feature Classification (`BUILD` / `INTEGRATE` / `CUT`)

| Component | Classification | Rationale |
|---|---|---|
| `.agents/plugins/marketplace.json` | **BUILD** | Enables repository plugin marketplace discovery (Perplexity Computer / Agent Plugins) |
| `plugin/` (`plugin.json`, `mcp.json`, `.well-known/ai-plugin.json`, `skills/circuit/SKILL.md`, `README.md`, `LICENSE`) | **BUILD** | Portable Agent Plugins 1.0 & Perplexity-compatible remote plugin package (zero credentials, zero local `stdio`) |
| `integrations/{perplexity,antigravity,claude,cursor,vscode,generic-mcp}/` | **BUILD** | Schema-native configuration templates per client |
| `install/{install.py,install.ps1,install.sh}` | **BUILD** | Stdlib-only OS-aware installer/upgrader/uninstaller/health checker with backups & consent |
| `scripts/package_plugin.py` | **BUILD** | Strict manifest/secret validator + byte-for-byte reproducible ZIP & `SHA256SUMS.txt` builder |
| `.github/workflows/plugin-release.yml` | **BUILD** | CI validation, test suite, reproducible ZIP artifact, and tagged GitHub Release publisher |
| `apps/api/oauth_gateway.py` | **INTEGRATE** | Existing M8 OAuth 2.1 + `/mcp`-only remote facade reused for Perplexity/Claude/Muse/Gemini Enterprise |
| `apps/api/app.py` & `apps/mcp/server.py` | **INTEGRATE** | Single shared 37-tool MCP gateway reused across all transports |
| `ecb/m8/` & `scripts/ecb_tunnel.py` | **INTEGRATE** | Existing endpoint generator, profile rotation, verifier, and OpenAI Secure MCP Tunnel helper |
| `packages/server/`, `packages/client/`, `packages/installer/` | **CUT** | Avoids duplicating existing canonical `ecb/`, `apps/`, `adapters/`, and `install/` modules |
| `npx -y @circuit-ai/installer` / `pipx run circuit-installer` | **CUT (Deferred)** | Not published to npm/PyPI yet; README documents only real, tested install commands |

## Client Compatibility Matrix

| Client | Mode | Config Schema | Status |
|---|---|---|---|
| **Antigravity** | Local STDIO | `~/.gemini/antigravity/mcp_config.json` (`mcpServers` + `cwd`) | **TESTED** (installer + live STDIO parity) |
| **ChatGPT Web** | OpenAI Secure MCP Tunnel (`CIRCUIT`) | OpenAI Platform Tunnel → `127.0.0.1:8000/mcp` | **TESTED** (live M7 G1–G8 PASS) |
| **Claude Web** | Remote HTTPS + OAuth 2.1 PKCE | `claude.ai/customize/connectors` | **TESTED** (live M8 cross-AI handoff PASS) |
| **Claude Code** | Local STDIO | `.mcp.json` / `~/.claude.json` (`mcpServers`, `type: stdio`) | **INSTALLER TESTED** (isolated temp dir) |
| **Cursor** | Local STDIO | `~/.cursor/mcp.json` (`mcpServers`, `${env:VAR}`) | **INSTALLER TESTED** (isolated temp dir) |
| **VS Code** | Local STDIO | `.vscode/mcp.json` (`servers`, `type: stdio`) | **INSTALLER TESTED** (isolated temp dir) |
| **Perplexity Computer / Web** | Remote HTTPS + OAuth 2.1 (Plugin ZIP / Marketplace) | `plugin/plugin.json` + `plugin/mcp.json` | **PACKAGE VALIDATED** (live click-through awaiting user) |
| **Meta Muse** | Remote HTTPS + Bearer/OAuth | `mcpServers` (`streamable-http`) | **DOCUMENTED** (live click-through awaiting user) |
| **Gemini Enterprise** | Remote HTTPS + OAuth 2.0 | `StreamableHTTP` only | **DOCUMENTED** (live click-through awaiting user) |
| **Gemini Web (Consumer)** | — | — | **UNSUPPORTED** |
