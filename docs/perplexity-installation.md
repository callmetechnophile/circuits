# Installing CIRCUIT in Perplexity Computer

## 1. Upload the Validated Plugin ZIP

1. Locate (or build) `dist/circuit-perplexity-plugin-v0.1.0.zip`:
   ```powershell
   python scripts/package_plugin.py --out-dir dist
   ```
2. Verify integrity using `dist/SHA256SUMS.txt`:
   ```powershell
   Get-FileHash dist\circuit-perplexity-plugin-v0.1.0.zip -Algorithm SHA256
   ```
3. In **Perplexity Computer → Plugins**, upload **`circuit-perplexity-plugin-v0.1.0.zip`** directly (archive files sit at ZIP root: `plugin.json`, `README.md`, `LICENSE`, `assets/icon.png`, `assets/circuit-logo.png`, `assets/circuit-concept.png`, `skills/circuit/SKILL.md`; well under the 20 MiB limit).
4. Once uploaded, Perplexity registers the skill as **`circuit:circuit`**.

Alternatively, import directly from GitHub:
`https://github.com/callmetechnophile/circuit/tree/main/plugin`

## 2. Connect Your Live Remote MCP Endpoint (Separate Step)

Because CIRCUIT is self-hosted and local-first, `plugin/mcp.json` is **intentionally omitted** (Perplexity's `mcp.json` spec rejects `stdio`, `headers`, and `${...}` placeholder URLs).

1. Start local persistent **SurrealDB** (`127.0.0.1:8010` — never expose publicly).
2. Start the CIRCUIT local bridge (`python -m apps.api.main`, `127.0.0.1:8000`).
3. Start the minimal OAuth 2.1 `/mcp`-only gateway:
   ```powershell
   python -m apps.api.oauth_gateway --host 127.0.0.1 --port 8050 --upstream http://127.0.0.1:8000 --public-base-url https://<your-domain>
   ```
4. Expose `127.0.0.1:8050` via an outbound HTTPS tunnel (e.g., a named Cloudflare Tunnel for a permanent domain).
5. In Perplexity → **Plugins → Add custom → Add MCP connector → Remote**:
   - **Name:** `CIRCUIT`
   - **Icon:** Upload `plugin/assets/circuit-logo.png` (`256×256` transparent PNG, `<10 KB`)
   - **MCP Server URL:** `https://<your-domain>/mcp`
   - **Transport:** `Streamable HTTP`
   - **Authentication:** `OAuth`
   - Or via CLI (displays **`CIRCUIT`** with the official logo instead of the default plug icon):
     ```bash
     perplexity computer connectors create "CIRCUIT" --url https://<your-domain>/mcp --transport streamable-http --auth oauth --description "Connect web AI agents to local IDEs and engineering development environments." --icon plugin/assets/circuit-logo.png
     perplexity computer connectors connect "CIRCUIT"
     ```
6. Approve PKCE `S256` consent using a **scoped non-admin** CIRCUIT API key (`python scripts/circuit_key.py perplexity-web`).

> **Why uploaded skill-only ZIPs show a plug icon & lowercase `circuit`:** Perplexity's upload profile for Agent Plugins 1.0.0 requires lowercase kebab-case `name` (`"circuit"`), ignores custom `icon` properties in `plugin.json`, and currently does not render `assets/icon.png` in the **Plugins** card for skill-only ZIP uploads. Perplexity renders custom names and icons on **custom remote MCP connectors** (and plugins created from them).

## 3. Verify Connectivity

- In Perplexity, call `project_list` and confirm only authorized projects are returned.
- Locally, run `python install/install.py check` to confirm SurrealDB (`127.0.0.1:8010`) and the CIRCUIT API (`127.0.0.1:8000`) are healthy.
- Note: uploading the plugin ZIP alone does **not** connect your local IDE or SurrealDB.

## 4. Security Notes

- Never commit API keys, `.env` files, or private certificates into plugin packages or Git.
- Keep SurrealDB bound strictly to `127.0.0.1:8010`.
- `FROZEN` decisions are immutable — use explicit `decision_supersede`.
- Reference spec: [`perplexityai/perplexity/docs/extend/plugins.md`](https://github.com/perplexityai/perplexity/blob/main/docs/extend/plugins.md).
