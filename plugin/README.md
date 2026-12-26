# CIRCUIT Perplexity Computer Plugin (`v0.1.0`)

Installable **Perplexity Computer / Agent Plugins 1.0.0** package for **CIRCUIT** — *A tool that connects web agents to local IDEs.*

## Package Contents

```text
plugin.json
README.md
LICENSE
skills/
  circuit/
    SKILL.md
```

## Important Limitations

- `mcp.json` is **intentionally omitted** because CIRCUIT is a self-hosted local-first bridge without a permanent public SaaS endpoint. Perplexity skips `stdio` servers, `headers`, and `${...}` placeholders in `mcp.json`.
- Uploading this plugin **does not** grant access to your local computer, IDE, or SurrealDB (`127.0.0.1:8010`).
- To connect Perplexity Computer to your live local bridge, follow [`docs/perplexity-installation.md`](https://github.com/callmetechnophile/circuit/blob/main/docs/perplexity-installation.md).
