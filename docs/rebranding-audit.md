# CIRCUIT Rebranding Audit Report

**Branch:** `chore/circuit-rebranding` (from `feature/ecb-m8-universal-mcp` at `25f82f8`)  
**Canonical Identity:** **CIRCUIT** — *A tool that connects web agents to local IDEs.*  
**Audit Date:** 2026-12-26  
**Repository Scanned:** 130 tracked files (`git ls-files`), 125 files with legacy hits

---

## 1. Occurrence Inventory

| Token Pattern | Count | Notes |
|---|---|---|
| `ecb` (case-insensitive word) | 918 | Mix of imports, env vars, DB identifiers, docs, and historical records |
| `ecb_` | 335 | Env prefix (`ECB_*`), token prefixes (`ecb_key_`, `ecb_oat_`, `ecb_ort_`, `ecb_oauth_`), test DB tags |
| `Engineering Context Bridge` | 16 | Product titles, doc headers, `pyproject.toml`, FastAPI/UI titles |

---

## 2. Classification & Decision Matrix

| Category | Examples | Action | Rationale |
|---|---|---|---|
| **Product identity** | `README.md`, `pyproject.toml` description/URLs, FastAPI title, `/connections` UI, OAuth consent UI, `docs/architecture.md`, `docs/mcp-and-api.md`, GitHub repo name & description | **UPDATE to CIRCUIT** | Canonical user- and developer-facing identity |
| **Historical references** | `ecb/BUILD.md`, `ecb/output-v1.md`–`v6.md`, `ecb/migration-*.md`, `ecb/m7-*.md`, `ecb/m8-*.md`, `ADR-M7-LIVE-1`, handoff UUIDs (`7058fb6b...`, `774b24c1...`), `RESEARCH_ARCHITECTURE.md` | **PRESERVE** | Immutable engineering provenance & validation evidence |
| **Technical identifiers** | Python package `ecb/`, env prefix `ECB_*`, SurrealDB namespace/db/volume/container (`ecb`, `ecb-surreal-local`, `ecb-surreal-local-vol`), 16 table names, `ecb-m7-live-validation`, `ecb-e2e-validation`, token prefixes (`ecb_key_`, `ecb_oat_`, `ecb_ort_`, `ecb_oauth_`), resource URIs (`ecb://`) | **PRESERVE** | Zero-breakage for live database records, running daemons, secrets, and existing IDE configs |
| **Compatibility interfaces** | `FastMCP(name="engineering-context-bridge")`, `GET /health` `"service": "ecb"` (add `"product": "circuit"`), `/mcp` path, `127.0.0.1:8010`, `127.0.0.1:8000`, `127.0.0.1:8050`, Antigravity STDIO config | **PRESERVE + ALIAS** | Prevents breaking active ChatGPT Web / Claude Web connectors & regression tests |
| **External dependencies** | `mcp`, `surrealdb`, `fastapi`, `uvicorn`, `httpx`, `cryptography`, `openai/tunnel-client`, `cloudflared` | **UNCHANGED** | Third-party packages |

---

## 3. GitHub State (Pre-Rename)

- **Current repo:** `callmetechnophile/circuits` (`viewerPermission: ADMIN`, default branch `main` at `49aad01`, 0 open PRs, 0 `.github/workflows`)
- **Target repo:** `callmetechnophile/circuit` (confirmed **available** via `gh repo view`)
- **Stale description:** `"Proposed agentic scientific research framework for reproducible literature review, hypothesis testing, and CUPRUM-backed execution."`
- **Target description:** `"CIRCUIT — A tool that connects web agents to local IDEs."`

---

## 4. Breaking-Change & Migration Notes

**Zero breaking changes** are introduced on `chore/circuit-rebranding`:
- Existing `from ecb...` imports continue to work.
- Existing `ECB_*` environment variables continue to work.
- Existing SurrealDB data, `ecb-m7-live-validation`, `ADR-M7-LIVE-1`, credentials, and audit history remain untouched.
- Existing `/mcp` endpoint, OAuth 2.1 flow, and OpenAI Secure MCP Tunnel (`CIRCUIT`) continue operating unchanged.
- `pyproject.toml` retains `name = "engineering-context-bridge"` as the distribution name for compatibility while updating product description, homepage, and repository URLs to `https://github.com/callmetechnophile/circuit`.
