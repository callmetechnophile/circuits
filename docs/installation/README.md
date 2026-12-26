# Installing CIRCUIT

**CIRCUIT** is distributed directly from [`github.com/callmetechnophile/circuit`](https://github.com/callmetechnophile/circuit).

> **Note on `npx` / `pipx`:** `@circuit-ai/installer` and `circuit-installer` are **not published** to npm/PyPI yet. Use the real, tested repository installers below.

## 1. Perplexity Computer (Remote Plugin / Marketplace)

Perplexity Computer does **not** support local STDIO MCP servers as remote connectors.

1. Run your local CIRCUIT bridge (`127.0.0.1:8000`) and minimal OAuth 2.1 `/mcp`-only gateway (`127.0.0.1:8050`) behind an outbound HTTPS tunnel (e.g., Cloudflare Tunnel). Never expose SurrealDB (`127.0.0.1:8010`).
2. Install via **either**:
   - **Repository marketplace discovery:** point connected-device discovery at `.agents/plugins/marketplace.json`.
   - **Plugin ZIP upload:** build locally with `python scripts/package_plugin.py --out-dir dist` (or download from GitHub Releases on tagged versions), verify `SHA256SUMS.txt`, and upload `circuit-perplexity-plugin-v0.1.0.zip`.
3. Issue a scoped non-admin CIRCUIT API key straight to your clipboard with `python scripts/circuit_key.py perplexity-web` (or `claude-web`, `gemini-enterprise`, `chatgpt-web`, `meta-muse`, `generic-http`) and approve the OAuth consent prompt.

## 2. Local IDE Installer (Antigravity, Claude Code, Cursor, VS Code)

Clone the repository and run the OS-aware installer (stdlib-only Python, prompts before editing, creates timestamped `.bak` backups, preserves unrelated MCP servers):

**Windows (PowerShell):**
```powershell
.\install\install.ps1 install -DryRun
.\install\install.ps1 install -Clients "antigravity,cursor,claude-code,vscode"
```

**macOS / Linux:**
```bash
sh install/install.sh install --dry-run
sh install/install.sh install --clients antigravity,cursor,claude-code,vscode
```

**Health check, upgrade, and uninstall:**
```powershell
python install/install.py check
python install/install.py upgrade --clients antigravity
python install/install.py uninstall --clients antigravity
```

## 3. Manual Schema Templates

See `integrations/`:
- `integrations/perplexity/` — remote Streamable HTTP / OAuth 2.1
- `integrations/antigravity/` — `~/.gemini/antigravity/mcp_config.json` (`mcpServers` + `cwd`)
- `integrations/claude/` — `.mcp.json` (`mcpServers`, `type: stdio`)
- `integrations/cursor/` — `~/.cursor/mcp.json` (`mcpServers`, `${env:VAR}`)
- `integrations/vscode/` — `.vscode/mcp.json` (`servers`, `type: stdio`)
- `integrations/generic-mcp/` — Streamable HTTP + Bearer header

## 4. Build & Verify Reproducible Plugin Package

```powershell
python scripts/package_plugin.py --validate-only
python scripts/package_plugin.py --out-dir dist
```
Generates `dist/circuit-perplexity-plugin-v0.1.0.zip` and `dist/SHA256SUMS.txt` byte-for-byte deterministically.

## 5. Troubleshooting

- Check local services: `python install/install.py check`
- Issue/copy a fresh scoped web-agent API key (`ecb_key_...`): `python scripts/circuit_key.py <platform>` (never paste an OpenAI `sk-` key into the OAuth consent screen).
- Confirm SurrealDB listens strictly on `127.0.0.1:8010`.
- Roll back any client config edit by restoring the adjacent `*.circuit-<timestamp>.bak` file.
- See [`docs/installation/architecture-audit.md`](architecture-audit.md) for the tested compatibility matrix.
