# CIRCUIT Perplexity Computer Plugin (`v0.1.0`)

<p>
  <img src="assets/circuit-logo.png" width="96" height="96" alt="CIRCUIT Logo" />
</p>

Installable **Perplexity Computer / Agent Plugins 1.0.0** package for **CIRCUIT** — *Connect web AI agents to local IDEs and engineering development environments.*

## Package Contents

```text
plugin.json
README.md
LICENSE
assets/
  icon.png             # 256x256 official logo (Agent Plugins default icon path)
  circuit-logo.png     # 256x256 official logo (transparent PNG, <10 KB)
  circuit-concept.png  # 500x500 concept artwork (preserved separately; not default icon)
skills/
  circuit/
    SKILL.md
```

> **Branding notes:**
> - Per the official [Agent Plugins specification](https://agent-plugins.org/specification), icons are discovered structurally at `assets/icon.png` rather than through an invented `icon` field inside `plugin.json`. Perplexity's upload profile also requires lowercase `name: "circuit"`.
> - A standalone `circuit-logo-500x500.png` source asset has not been supplied yet; `circuit-concept.png` is preserved strictly as concept artwork and is never substituted as the product icon.

## Important Limitations

- `mcp.json` is **intentionally omitted** because CIRCUIT is a self-hosted local-first bridge without a permanent public SaaS endpoint. Perplexity skips `stdio` servers, `headers`, and `${...}` placeholders in `mcp.json`.
- Uploading this plugin **does not** grant access to your local computer, IDE, or database.
- To connect Perplexity Computer to your live local bridge, follow [`docs/perplexity-installation.md`](https://github.com/callmetechnophile/circuit/blob/main/docs/perplexity-installation.md).
