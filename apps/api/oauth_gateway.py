"""Minimal public-facing OAuth 2.1 + /mcp-only reverse proxy for ECB M8.

Designed to sit behind a TLS ingress (e.g., Cloudflare Tunnel) on a dedicated
loopback port (default `127.0.0.1:8050`) so external web AI platforms
(Claude Web, Gemini Enterprise, Perplexity Web, Meta Muse) can connect using
OAuth 2.1 (PKCE S256 + RFC 7591 DCR + RFC 9728 / RFC 8414 metadata) OR direct
ECB Bearer API keys.

Security guarantees:
- STRICT route allowlist: exposes ONLY `/health`, `/.well-known/*`,
  `/oauth/register`, `/oauth/authorize`, `/oauth/token`, and `/mcp`.
- Returns 404 for `/api/v1/*`, `/docs`, `/openapi.json`, `/connections`, etc.
- Never auto-approves OAuth consent: operator must supply a valid ECB Bearer key
  (verified live against the loopback ECB API; never logged or stored in HTML).
- Authorization codes are single-use, 5-minute TTL, PKCE `S256` mandatory.
- Issued tokens are stored only as SHA-256 hashes in memory.
- SurrealDB (`127.0.0.1:8010`) is never exposed or referenced directly.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import html
import os
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
import uvicorn
from fastapi import FastAPI, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

_AUTH_CODE_TTL_S = 300
_ACCESS_TOKEN_TTL_S = 3600
_REFRESH_TOKEN_TTL_S = 86400
_MAX_REGISTERED_CLIENTS = 200
_ALLOWED_CALLBACK_SCHEMES = frozenset({"https"})


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _pkce_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _valid_redirect_uri(uri: str) -> bool:
    parsed = urlparse(uri)
    if parsed.scheme in _ALLOWED_CALLBACK_SCHEMES and bool(parsed.netloc):
        return True
    return parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")


@dataclass(slots=True)
class _RegisteredClient:
    client_id: str
    client_name: str
    redirect_uris: list[str]
    created_at: float


@dataclass(slots=True)
class _AuthCode:
    code_hash: str
    client_id: str
    redirect_uri: str
    code_challenge: str
    scope: str
    upstream_api_key: str
    expires_at: float
    used: bool = False


@dataclass(slots=True)
class _TokenEntry:
    token_hash: str
    client_id: str
    scope: str
    upstream_api_key: str
    expires_at: float
    kind: str  # "access" | "refresh"


def create_oauth_gateway_app(
    *,
    upstream_base_url: str = "http://127.0.0.1:8000",
    public_base_url: str = "http://127.0.0.1:8050",
    mcp_path: str = "/mcp",
) -> FastAPI:
    """Create the minimal MCP-only OAuth 2.1 facade FastAPI app."""
    upstream = upstream_base_url.rstrip("/")
    norm_path = mcp_path if mcp_path.startswith("/") else f"/{mcp_path}"
    upstream_host = urlparse(upstream).netloc

    clients: dict[str, _RegisteredClient] = {}
    auth_codes: dict[str, _AuthCode] = {}
    tokens: dict[str, _TokenEntry] = {}

    def _public_origin(request: Request) -> str:
        # Prefer explicit public base URL when configured to HTTPS; otherwise infer.
        if public_base_url.startswith("https://"):
            return public_base_url.rstrip("/")
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        host = request.headers.get("x-forwarded-host") or request.headers.get("host")
        if host:
            return f"{proto}://{host}".rstrip("/")
        return public_base_url.rstrip("/")

    def _prune_expired() -> None:
        now = time.time()
        for k in [k for k, v in auth_codes.items() if v.expires_at < now or v.used]:
            auth_codes.pop(k, None)
        for k in [k for k, v in tokens.items() if v.expires_at < now]:
            tokens.pop(k, None)

    async def _validate_ecb_key(candidate: str) -> bool:
        if not candidate or len(candidate) < 12:
            return False
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(
                    f"{upstream}/api/v1/projects",
                    headers={"Authorization": f"Bearer {candidate}"},
                )
                return r.status_code == 200
        except Exception:
            return False

    app = FastAPI(
        title="CIRCUIT OAuth 2.1 MCP Gateway",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/.well-known/oauth-protected-resource")
    @app.get(f"/.well-known/oauth-protected-resource{norm_path}")
    def protected_resource_metadata(request: Request) -> dict[str, Any]:
        origin = _public_origin(request)
        return {
            "resource": f"{origin}{norm_path}",
            "authorization_servers": [origin],
            "bearer_methods_supported": ["header"],
            "scopes_supported": ["ecb:read", "ecb:write"],
        }

    @app.get("/.well-known/oauth-authorization-server")
    def authorization_server_metadata(request: Request) -> dict[str, Any]:
        origin = _public_origin(request)
        return {
            "issuer": origin,
            "authorization_endpoint": f"{origin}/oauth/authorize",
            "token_endpoint": f"{origin}/oauth/token",
            "registration_endpoint": f"{origin}/oauth/register",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
            "scopes_supported": ["ecb:read", "ecb:write"],
        }

    @app.post("/oauth/register", status_code=201)
    async def register_client(request: Request) -> Response:
        body = await request.json()
        raw_redirects = body.get("redirect_uris", [])
        if not isinstance(raw_redirects, list) or not raw_redirects:
            return JSONResponse(
                {"error": "invalid_redirect_uri", "error_description": "redirect_uris required"},
                status_code=400,
            )
        redirect_uris = [str(u).strip() for u in raw_redirects]
        if not all(_valid_redirect_uri(u) for u in redirect_uris):
            return JSONResponse(
                {
                    "error": "invalid_redirect_uri",
                    "error_description": "Only HTTPS (or loopback HTTP) redirect URIs allowed.",
                },
                status_code=400,
            )
        if len(clients) >= _MAX_REGISTERED_CLIENTS:
            oldest = min(clients.values(), key=lambda c: c.created_at)
            clients.pop(oldest.client_id, None)
        cid = f"ecb_oauth_{secrets.token_urlsafe(12)}"
        cname = str(body.get("client_name") or "MCP Web Client")[:80]
        clients[cid] = _RegisteredClient(
            client_id=cid,
            client_name=cname,
            redirect_uris=redirect_uris,
            created_at=time.time(),
        )
        return JSONResponse(
            {
                "client_id": cid,
                "client_name": cname,
                "redirect_uris": redirect_uris,
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            },
            status_code=201,
        )

    @app.get("/oauth/authorize")
    def authorize_form(
        response_type: str = Query(...),
        client_id: str = Query(...),
        redirect_uri: str = Query(...),
        code_challenge: str = Query(...),
        code_challenge_method: str = Query("S256"),
        scope: str = Query("ecb:read ecb:write"),
        state: str = Query(""),
    ) -> Response:
        if response_type != "code":
            return JSONResponse({"error": "unsupported_response_type"}, status_code=400)
        if code_challenge_method != "S256" or not code_challenge:
            return JSONResponse(
                {"error": "invalid_request", "error_description": "PKCE S256 required."},
                status_code=400,
            )
        if not _valid_redirect_uri(redirect_uri):
            return JSONResponse({"error": "invalid_redirect_uri"}, status_code=400)
        reg = clients.get(client_id)
        if reg is not None and redirect_uri not in reg.redirect_uris:
            return JSONResponse({"error": "invalid_redirect_uri"}, status_code=400)
        display_client = html.escape(reg.client_name if reg else client_id)
        display_uri = html.escape(redirect_uri)
        esc_cid = html.escape(client_id, quote=True)
        esc_uri = html.escape(redirect_uri, quote=True)
        esc_cc = html.escape(code_challenge, quote=True)
        esc_scope = html.escape(scope, quote=True)
        esc_state = html.escape(state, quote=True)
        page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/>
<title>Authorize CIRCUIT MCP Access</title>
<style>body{{font-family:system-ui,sans-serif;background:#0b0e14;color:#e6edf3;padding:40px;}}
.box{{max-width:460px;margin:0 auto;background:#131823;border:1px solid #263042;
border-radius:10px;padding:24px;}}
input{{width:100%;padding:10px;margin:10px 0;background:#0b0e14;color:#e6edf3;
border:1px solid #263042;border-radius:6px;box-sizing:border-box;}}
button{{width:100%;padding:10px;background:#1f6feb;color:#fff;border:none;
border-radius:6px;font-weight:600;cursor:pointer;}}
.muted{{color:#93a1b5;font-size:12px;word-break:break-all;}}</style></head>
<body><div class="box"><h2>Authorize CIRCUIT MCP Connector</h2>
<p>Client: <strong>{display_client}</strong></p>
<p class="muted">Callback: {display_uri}</p>
<p class="muted">Scope: {html.escape(scope)}</p>
<form method="post" action="/oauth/authorize">
<input type="hidden" name="client_id" value="{esc_cid}"/>
<input type="hidden" name="redirect_uri" value="{esc_uri}"/>
<input type="hidden" name="code_challenge" value="{esc_cc}"/>
<input type="hidden" name="scope" value="{esc_scope}"/>
<input type="hidden" name="state" value="{esc_state}"/>
<label>Enter a scoped non-admin CIRCUIT API key to authorize:</label>
<input type="password" name="ecb_api_key" placeholder="ecb_key_..." required/>
<button type="submit">Approve &amp; Authorize</button>
</form></div></body></html>"""
        return HTMLResponse(page)

    @app.post("/oauth/authorize")
    async def authorize_submit(
        client_id: str = Form(...),
        redirect_uri: str = Form(...),
        code_challenge: str = Form(...),
        scope: str = Form("ecb:read ecb:write"),
        state: str = Form(""),
        ecb_api_key: str = Form(...),
    ) -> Response:
        _prune_expired()
        if not _valid_redirect_uri(redirect_uri) or not code_challenge:
            return JSONResponse({"error": "invalid_request"}, status_code=400)
        reg = clients.get(client_id)
        if reg is not None and redirect_uri not in reg.redirect_uris:
            return JSONResponse({"error": "invalid_redirect_uri"}, status_code=400)
        if not await _validate_ecb_key(ecb_api_key.strip()):
            return HTMLResponse(
                "<h3>Authorization denied: invalid or revoked ECB API key.</h3>",
                status_code=403,
            )
        raw_code = secrets.token_urlsafe(32)
        c_hash = _sha256_hex(raw_code)
        auth_codes[c_hash] = _AuthCode(
            code_hash=c_hash,
            client_id=client_id,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            scope=scope,
            upstream_api_key=ecb_api_key.strip(),
            expires_at=time.time() + _AUTH_CODE_TTL_S,
        )
        qs: dict[str, str] = {"code": raw_code}
        if state:
            qs["state"] = state
        sep = "&" if "?" in redirect_uri else "?"
        return RedirectResponse(f"{redirect_uri}{sep}{urlencode(qs)}", status_code=302)

    @app.post("/oauth/token")
    async def token_endpoint(request: Request) -> Response:
        _prune_expired()
        ct = request.headers.get("content-type", "")
        if "application/json" in ct:
            data = await request.json()
        else:
            form = await request.form()
            data = dict(form)
        grant_type = str(data.get("grant_type", ""))

        def _issue_pair(client_id: str, scope: str, upstream_key: str) -> JSONResponse:
            now = time.time()
            access = f"ecb_oat_{secrets.token_urlsafe(32)}"
            refresh = f"ecb_ort_{secrets.token_urlsafe(32)}"
            tokens[_sha256_hex(access)] = _TokenEntry(
                token_hash=_sha256_hex(access),
                client_id=client_id,
                scope=scope,
                upstream_api_key=upstream_key,
                expires_at=now + _ACCESS_TOKEN_TTL_S,
                kind="access",
            )
            tokens[_sha256_hex(refresh)] = _TokenEntry(
                token_hash=_sha256_hex(refresh),
                client_id=client_id,
                scope=scope,
                upstream_api_key=upstream_key,
                expires_at=now + _REFRESH_TOKEN_TTL_S,
                kind="refresh",
            )
            return JSONResponse(
                {
                    "access_token": access,
                    "token_type": "Bearer",
                    "expires_in": _ACCESS_TOKEN_TTL_S,
                    "refresh_token": refresh,
                    "scope": scope,
                }
            )

        if grant_type == "authorization_code":
            code = str(data.get("code", ""))
            verifier = str(data.get("code_verifier", ""))
            redirect_uri = str(data.get("redirect_uri", ""))
            entry = auth_codes.get(_sha256_hex(code))
            if entry is None or entry.used or entry.expires_at < time.time():
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            if redirect_uri and redirect_uri != entry.redirect_uri:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            if not verifier or not hmac.compare_digest(_pkce_s256(verifier), entry.code_challenge):
                return JSONResponse(
                    {"error": "invalid_grant", "error_description": "PKCE verification failed."},
                    status_code=400,
                )
            entry.used = True
            return _issue_pair(entry.client_id, entry.scope, entry.upstream_api_key)

        if grant_type == "refresh_token":
            raw_ref = str(data.get("refresh_token", ""))
            ref_hash = _sha256_hex(raw_ref)
            ref = tokens.pop(ref_hash, None)
            if ref is None or ref.kind != "refresh" or ref.expires_at < time.time():
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            return _issue_pair(ref.client_id, ref.scope, ref.upstream_api_key)

        return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)

    @app.api_route(norm_path, methods=["GET", "POST", "DELETE"])
    async def proxy_mcp(request: Request) -> Response:
        _prune_expired()
        origin = _public_origin(request)
        www_auth = (
            f'Bearer resource_metadata="{origin}/.well-known/oauth-protected-resource{norm_path}"'
        )
        auth_hdr = request.headers.get("authorization", "")
        bearer = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
        if not bearer:
            bearer = request.headers.get("x-api-key", "").strip()
        if not bearer:
            return JSONResponse(
                {"error": "unauthorized", "error_description": "Bearer token required."},
                status_code=401,
                headers={"WWW-Authenticate": www_auth},
            )

        tok_entry = tokens.get(_sha256_hex(bearer))
        if tok_entry is not None:
            if tok_entry.kind != "access" or tok_entry.expires_at < time.time():
                return JSONResponse(
                    {"error": "invalid_token"},
                    status_code=401,
                    headers={"WWW-Authenticate": www_auth},
                )
            upstream_key = tok_entry.upstream_api_key
        elif bearer.startswith("ecb_key_"):
            upstream_key = bearer
        else:
            return JSONResponse(
                {"error": "invalid_token"},
                status_code=401,
                headers={"WWW-Authenticate": www_auth},
            )

        forward_headers: dict[str, str] = {
            "host": upstream_host,
            "authorization": f"Bearer {upstream_key}",
        }
        for hdr in ("accept", "content-type", "mcp-session-id", "last-event-id"):
            val = request.headers.get(hdr)
            if val:
                forward_headers[hdr] = val

        body = await request.body()
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.request(
                request.method,
                f"{upstream}{norm_path}",
                headers=forward_headers,
                content=body,
            )
        out_headers: dict[str, str] = {}
        for hdr in ("content-type", "mcp-session-id", "www-authenticate"):
            val = resp.headers.get(hdr)
            if val:
                out_headers[hdr] = val
        return Response(content=resp.content, status_code=resp.status_code, headers=out_headers)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ECB minimal OAuth 2.1 + /mcp-only gateway.")
    parser.add_argument("--host", default=os.environ.get("ECB_OAUTH_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("ECB_OAUTH_PORT", "8050")))
    parser.add_argument(
        "--upstream", default=os.environ.get("ECB_OAUTH_UPSTREAM", "http://127.0.0.1:8000")
    )
    parser.add_argument(
        "--public-base-url",
        default=os.environ.get("ECB_PUBLIC_MCP_BASE_URL", "http://127.0.0.1:8050"),
    )
    args = parser.parse_args()
    app = create_oauth_gateway_app(
        upstream_base_url=args.upstream,
        public_base_url=args.public_base_url,
    )
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
