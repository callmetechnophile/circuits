# CIRCUIT Integration — Google Gemini Connected Apps

> **Platform Scope:** Google **Gemini Enterprise / Team / Business** Connected Apps support custom remote MCP connectors over **Streamable HTTP only** (legacy SSE is unsupported). Consumer `gemini.google.com` does not support custom remote MCP URLs.

## Official OAuth 2.0 Details

- **Redirect URI:** `https://vertexaisearch.cloud.google.com/oauth-redirect`
- **Transport:** **Streamable HTTP** (`https://<your-domain>/mcp`)
- **Discovery Metadata:**
  - `/.well-known/oauth-protected-resource/mcp` (RFC 9728)
  - `/.well-known/oauth-authorization-server` (RFC 8414)
- **Token Revocation:** `POST /oauth/revoke` (RFC 7009)
- **Client Auth Methods:** `client_secret_post`, `client_secret_basic`, or DCR + PKCE `S256`

## Branding & Logo

- **Display name:** `CIRCUIT`
- **Custom connector icon:** Google Gemini Enterprise / Connected Console does not read an arbitrary `icon` field from OAuth metadata; upload [`plugin/assets/circuit-logo.png`](../../plugin/assets/circuit-logo.png) (`256×256`, transparent PNG, `<10 KB`) directly when registering the OAuth app brand in Google Cloud Console / Connected Console.
- The CIRCUIT MCP server also advertises the official `256×256` icon via standard MCP `Implementation.icons` during `initialize`.

## Quick Setup

See [`docs/gemini-connected-apps.md`](../../docs/gemini-connected-apps.md) for full environment variable setup, security controls, and acceptance verification.
