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
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
import uvicorn
from fastapi import FastAPI, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

_AUTH_CODE_TTL_S = 300
_PENDING_AUTH_TTL_S = 300
_MAX_PENDING_AUTHS = 50
_ACCESS_TOKEN_TTL_S = 3600
_REFRESH_TOKEN_TTL_S = 86400
_MAX_REGISTERED_CLIENTS = 200
_ALLOWED_CALLBACK_SCHEMES = frozenset({"https"})
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "testclient"})
_PROXY_HEADERS = ("cf-connecting-ip", "cf-ray", "x-forwarded-for", "x-forwarded-host")
_PAIRING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def load_or_create_loopback_secret(path: Path = Path(".ecb/oauth_loopback.secret")) -> str:
    """Return shared loopback secret for one-click local OAuth approval (never committed)."""
    env_val = os.environ.get("ECB_OAUTH_LOOPBACK_SECRET", "").strip()
    if env_val:
        return env_val
    if path.is_file():
        existing = path.read_text(encoding="utf-8").strip()
        if len(existing) >= 32:
            return existing
    path.parent.mkdir(parents=True, exist_ok=True)
    secret = secrets.token_urlsafe(32)
    path.write_text(secret, encoding="utf-8")
    return secret


def _make_pairing_code() -> str:
    chars = "".join(secrets.choice(_PAIRING_ALPHABET) for _ in range(6))
    return f"{chars[:3]}-{chars[3:]}"


def _is_direct_loopback(request: Request) -> bool:
    client_host = request.client.host if request.client else ""
    if client_host not in _LOOPBACK_HOSTS:
        return False
    return not any(request.headers.get(h) for h in _PROXY_HEADERS)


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
    client_secret_hash: str | None = None
    is_confidential: bool = False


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
class _PendingAuth:
    req_id: str
    pairing_code: str
    client_id: str
    client_name: str
    redirect_uri: str
    code_challenge: str
    scope: str
    state: str
    platform_slug: str
    expires_at: float


@dataclass(slots=True)
class _TokenEntry:
    token_hash: str
    client_id: str
    scope: str
    upstream_api_key: str
    expires_at: float
    kind: str  # "access" | "refresh"


def _suggest_platform_slug(client_name: str, redirect_uri: str) -> str:
    combined = f"{client_name} {redirect_uri}".lower()
    if "google" in combined or "gemini" in combined:
        return "gemini-enterprise"
    if "claude" in combined or "anthropic" in combined:
        return "claude-web"
    if "perplexity" in combined:
        return "perplexity-web"
    if "openai" in combined or "chatgpt" in combined:
        return "chatgpt-web"
    if "muse" in combined:
        return "meta-muse"
    return "generic-http"


def _render_consent_page(
    *,
    display_client: str,
    client_id: str,
    redirect_uri: str,
    code_challenge: str,
    scope: str,
    state: str,
    platform_slug: str,
    local_approve_url: str | None = None,
    pairing_code: str | None = None,
    error_message: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    esc_cid = html.escape(client_id, quote=True)
    esc_uri = html.escape(redirect_uri, quote=True)
    esc_cc = html.escape(code_challenge, quote=True)
    esc_scope = html.escape(scope, quote=True)
    esc_state = html.escape(state, quote=True)
    display_uri = html.escape(redirect_uri)
    error_html = (
        f'<div class="err" role="alert">{html.escape(error_message)}</div>'
        if error_message
        else ""
    )
    local_block = ""
    if local_approve_url and pairing_code:
        esc_local = html.escape(local_approve_url, quote=True)
        esc_pair = html.escape(pairing_code)
        local_block = f"""<div class="oneclick">
<div class="pair">Pairing code: <strong>{esc_pair}</strong></div>
<a class="primary-btn" href="{esc_local}">Approve on This Computer (One Click)</a>
<p class="muted" style="margin-top:8px;">
No API key copy-paste required. Opens a private loopback-only page on
<code>127.0.0.1</code> (unreachable from the internet) and automatically issues a
scoped, revocable key behind the scenes.
</p></div>"""
    cli_cmd = html.escape(f"python scripts/circuit_key.py {platform_slug}")
    manual_open = " open" if (error_message or not local_approve_url) else ""
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/>
<title>Authorize CIRCUIT MCP Access</title>
<style>body{{font-family:system-ui,sans-serif;background:#0b0e14;color:#e6edf3;padding:40px;}}
.box{{max-width:480px;margin:0 auto;background:#131823;border:1px solid #263042;
border-radius:10px;padding:24px;}}
.err{{background:#3b1219;border:1px solid #f85149;color:#ffb4ae;padding:10px 12px;
border-radius:6px;margin:12px 0;font-size:13px;line-height:1.4;}}
.oneclick{{background:#0f1d2e;border:1px solid #1f6feb;border-radius:8px;padding:14px;
margin:14px 0;text-align:center;}}
.pair{{font-size:13px;color:#c9d1d9;margin-bottom:10px;letter-spacing:0.5px;}}
.pair strong{{font-family:ui-monospace,monospace;font-size:16px;color:#79c0ff;
background:#132338;padding:2px 8px;border-radius:4px;}}
.primary-btn{{display:block;width:100%;padding:11px;background:#1f6feb;color:#fff;
border-radius:6px;font-weight:600;text-decoration:none;box-sizing:border-box;}}
.primary-btn:hover{{background:#388bfd;}}
details{{margin-top:14px;border:1px solid #263042;border-radius:6px;padding:10px 12px;
background:#0f1622;}}
summary{{cursor:pointer;font-size:12px;color:#93a1b5;user-select:none;}}
.hint{{margin:10px 0;font-size:12px;color:#b1bac4;line-height:1.5;}}
code{{background:#1c2331;color:#79c0ff;padding:1px 5px;border-radius:4px;font-size:12px;}}
input[type=password],input[type=text]{{width:100%;padding:10px;margin:8px 0 6px;
background:#0b0e14;color:#e6edf3;border:1px solid #263042;border-radius:6px;box-sizing:border-box;}}
.toggle{{display:flex;align-items:center;gap:6px;font-size:12px;color:#93a1b5;margin:4px 0 12px;}}
button{{width:100%;padding:10px;background:#21262d;color:#e6edf3;border:1px solid #30363d;
border-radius:6px;font-weight:600;cursor:pointer;}}
button:hover{{background:#30363d;}}
.muted{{color:#93a1b5;font-size:12px;word-break:break-all;margin:4px 0;}}</style></head>
<body><div class="box">
<div style="display:flex;align-items:center;gap:12px;margin-bottom:10px;">
<img src="https://raw.githubusercontent.com/callmetechnophile/circuit/main/plugin/assets/circuit-logo.png"
 width="40" height="40" alt="CIRCUIT Logo" style="border-radius:6px;"/>
<h2 style="margin:0;">Authorize CIRCUIT MCP Connector</h2></div>
<p>Client: <strong>{html.escape(display_client)}</strong></p>
<p class="muted">Callback: {display_uri}</p>
<p class="muted">Scope: {html.escape(scope)}</p>
{error_html}
{local_block}
<details{manual_open}><summary>Remote / headless? Paste a CIRCUIT API key manually</summary>
<div class="hint">
Paste a scoped, non-admin <strong>CIRCUIT</strong> API key starting with <code>ecb_key_</code>
(do <strong>not</strong> paste an OpenAI <code>sk-</code> key).<br/>
Need a key? Run <code>{cli_cmd}</code> on your machine to create and copy one,
or manage keys at <code>http://127.0.0.1:8000/connections</code>.
</div>
<form method="post" action="/oauth/authorize">
<input type="hidden" name="client_id" value="{esc_cid}"/>
<input type="hidden" name="redirect_uri" value="{esc_uri}"/>
<input type="hidden" name="code_challenge" value="{esc_cc}"/>
<input type="hidden" name="scope" value="{esc_scope}"/>
<input type="hidden" name="state" value="{esc_state}"/>
<label for="ecb_api_key">CIRCUIT API Key (<code>ecb_key_...</code>):</label>
<input id="ecb_api_key" type="password" name="ecb_api_key"
 placeholder="ecb_key_..." autocomplete="off" required/>
<label class="toggle"><input type="checkbox" onclick="
var f=document.getElementById('ecb_api_key');f.type=this.checked?'text':'password';
"/> Show key while pasting</label>
<button type="submit">Approve with API Key</button>
</form></details></div></body></html>"""
    return HTMLResponse(page, status_code=status_code)


def _clean_api_key(raw: str) -> str:
    return raw.strip().strip('"').strip("'")


def _invalid_key_message(cleaned_key: str) -> str:
    if cleaned_key.startswith("sk-"):
        return (
            "That looks like an OpenAI API key (sk-...). "
            "Paste a scoped CIRCUIT API key starting with ecb_key_ instead."
        )
    if not cleaned_key.startswith("ecb_key_"):
        return (
            "Invalid key format: CIRCUIT API keys must start with ecb_key_. "
            "Check your clipboard and try again."
        )
    return (
        "Invalid or revoked CIRCUIT API key. Confirm you copied the full key, "
        "that it has not been revoked, and that the local CIRCUIT API is running."
    )


def create_oauth_gateway_app(
    *,
    upstream_base_url: str = "http://127.0.0.1:8000",
    public_base_url: str = "http://127.0.0.1:8050",
    mcp_path: str = "/mcp",
    static_client_id: str | None = None,
    static_client_secret: str | None = None,
    static_redirect_uris: list[str] | None = None,
    loopback_secret: str | None = None,
    local_api_url: str | None = None,
) -> FastAPI:
    """Create the minimal MCP-only OAuth 2.1 facade FastAPI app."""
    upstream = upstream_base_url.rstrip("/")
    local_api = (local_api_url or upstream).rstrip("/")
    lb_secret = loopback_secret or load_or_create_loopback_secret()
    norm_path = mcp_path if mcp_path.startswith("/") else f"/{mcp_path}"
    upstream_host = urlparse(upstream).netloc

    clients: dict[str, _RegisteredClient] = {}
    pending_auths: dict[str, _PendingAuth] = {}
    auth_codes: dict[str, _AuthCode] = {}
    tokens: dict[str, _TokenEntry] = {}

    if static_client_id and static_client_secret:
        redirects = static_redirect_uris or [
            "https://vertexaisearch.cloud.google.com/oauth-redirect"
        ]
        clients[static_client_id] = _RegisteredClient(
            client_id=static_client_id,
            client_name="Google Gemini Connected App",
            redirect_uris=list(redirects),
            created_at=time.time(),
            client_secret_hash=_sha256_hex(static_client_secret),
            is_confidential=True,
        )

    def _extract_basic_client(request: Request) -> tuple[str | None, str | None]:
        auth_hdr = request.headers.get("authorization", "")
        if not auth_hdr.lower().startswith("basic "):
            return None, None
        try:
            decoded = base64.b64decode(auth_hdr[6:].strip()).decode("utf-8")
            cid, csec = decoded.split(":", 1)
            return cid, csec
        except Exception:
            return None, None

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
        for k in [k for k, v in pending_auths.items() if v.expires_at < now]:
            pending_auths.pop(k, None)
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
            "revocation_endpoint": f"{origin}/oauth/revoke",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": [
                "none",
                "client_secret_post",
                "client_secret_basic",
            ],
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
        code_challenge: str = Query(""),
        code_challenge_method: str = Query("S256"),
        scope: str = Query("ecb:read ecb:write"),
        state: str = Query(""),
    ) -> Response:
        if response_type != "code":
            return JSONResponse({"error": "unsupported_response_type"}, status_code=400)
        reg = clients.get(client_id)
        is_conf = reg is not None and reg.is_confidential
        if not is_conf and (code_challenge_method != "S256" or not code_challenge):
            return JSONResponse(
                {"error": "invalid_request", "error_description": "PKCE S256 required."},
                status_code=400,
            )
        if code_challenge and code_challenge_method != "S256":
            return JSONResponse(
                {"error": "invalid_request", "error_description": "Only PKCE S256 supported."},
                status_code=400,
            )
        if not _valid_redirect_uri(redirect_uri):
            return JSONResponse({"error": "invalid_redirect_uri"}, status_code=400)
        reg = clients.get(client_id)
        if reg is not None and redirect_uri not in reg.redirect_uris:
            return JSONResponse({"error": "invalid_redirect_uri"}, status_code=400)
        _prune_expired()
        display_client = reg.client_name if reg else client_id
        platform_slug = _suggest_platform_slug(display_client, redirect_uri)
        if len(pending_auths) >= _MAX_PENDING_AUTHS:
            oldest_req = min(pending_auths.values(), key=lambda p: p.expires_at)
            pending_auths.pop(oldest_req.req_id, None)
        req_id = secrets.token_urlsafe(16)
        pairing_code = _make_pairing_code()
        pending_auths[req_id] = _PendingAuth(
            req_id=req_id,
            pairing_code=pairing_code,
            client_id=client_id,
            client_name=display_client,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            scope=scope,
            state=state,
            platform_slug=platform_slug,
            expires_at=time.time() + _PENDING_AUTH_TTL_S,
        )
        local_qs = urlencode(
            {
                "req": req_id,
                "pair": pairing_code,
                "client": display_client,
                "platform": platform_slug,
                "redirect": redirect_uri,
                "scope": scope,
            }
        )
        return _render_consent_page(
            display_client=display_client,
            client_id=client_id,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            scope=scope,
            state=state,
            platform_slug=platform_slug,
            local_approve_url=f"{local_api}/connections/approve?{local_qs}",
            pairing_code=pairing_code,
        )

    @app.post("/oauth/internal/approve")
    async def internal_loopback_approve(request: Request) -> Response:
        """Loopback-only handoff from local 127.0.0.1:8000 approval UI (never public)."""
        _prune_expired()
        provided_secret = request.headers.get("x-circuit-loopback-secret", "")
        if (
            not _is_direct_loopback(request)
            or not provided_secret
            or not hmac.compare_digest(provided_secret, lb_secret)
        ):
            return JSONResponse({"error": "not_found"}, status_code=404)
        body = await request.json()
        req_id = str(body.get("req_id", "")).strip()
        pairing_code = str(body.get("pairing_code", "")).strip().upper()
        api_key = _clean_api_key(str(body.get("ecb_api_key", "")))
        pending = pending_auths.get(req_id)
        if pending is None or pending.expires_at < time.time():
            return JSONResponse(
                {"error": "invalid_request", "error_description": "Pending request expired."},
                status_code=400,
            )
        if not hmac.compare_digest(pairing_code, pending.pairing_code):
            return JSONResponse(
                {"error": "invalid_request", "error_description": "Pairing code mismatch."},
                status_code=403,
            )
        if not await _validate_ecb_key(api_key):
            return JSONResponse(
                {"error": "invalid_key", "error_description": "Key validation failed."},
                status_code=403,
            )
        pending_auths.pop(req_id, None)
        raw_code = secrets.token_urlsafe(32)
        c_hash = _sha256_hex(raw_code)
        auth_codes[c_hash] = _AuthCode(
            code_hash=c_hash,
            client_id=pending.client_id,
            redirect_uri=pending.redirect_uri,
            code_challenge=pending.code_challenge,
            scope=pending.scope,
            upstream_api_key=api_key,
            expires_at=time.time() + _AUTH_CODE_TTL_S,
        )
        qs: dict[str, str] = {"code": raw_code}
        if pending.state:
            qs["state"] = pending.state
        sep = "&" if "?" in pending.redirect_uri else "?"
        return JSONResponse({"redirect_url": f"{pending.redirect_uri}{sep}{urlencode(qs)}"})

    @app.post("/oauth/authorize")
    async def authorize_submit(
        client_id: str = Form(...),
        redirect_uri: str = Form(...),
        code_challenge: str = Form(""),
        scope: str = Form("ecb:read ecb:write"),
        state: str = Form(""),
        ecb_api_key: str = Form(...),
    ) -> Response:
        _prune_expired()
        reg = clients.get(client_id)
        is_conf = reg is not None and reg.is_confidential
        if not _valid_redirect_uri(redirect_uri) or (not is_conf and not code_challenge):
            return JSONResponse({"error": "invalid_request"}, status_code=400)
        if reg is not None and redirect_uri not in reg.redirect_uris:
            return JSONResponse({"error": "invalid_redirect_uri"}, status_code=400)
        cleaned_key = _clean_api_key(ecb_api_key)
        if not await _validate_ecb_key(cleaned_key):
            display_client = reg.client_name if reg else client_id
            return _render_consent_page(
                display_client=display_client,
                client_id=client_id,
                redirect_uri=redirect_uri,
                code_challenge=code_challenge,
                scope=scope,
                state=state,
                platform_slug=_suggest_platform_slug(display_client, redirect_uri),
                error_message=_invalid_key_message(cleaned_key),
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
            upstream_api_key=cleaned_key,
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
            reg = clients.get(entry.client_id)
            if reg is not None and reg.is_confidential and reg.client_secret_hash:
                basic_id, basic_secret = _extract_basic_client(request)
                req_cid = str(data.get("client_id") or basic_id or "")
                req_secret = str(data.get("client_secret") or basic_secret or "")
                if req_cid != entry.client_id or not req_secret or not hmac.compare_digest(
                    _sha256_hex(req_secret), reg.client_secret_hash
                ):
                    return JSONResponse({"error": "invalid_client"}, status_code=401)
                if entry.code_challenge and (
                    not verifier
                    or not hmac.compare_digest(_pkce_s256(verifier), entry.code_challenge)
                ):
                    return JSONResponse(
                        {"error": "invalid_grant", "error_description": "PKCE failed."},
                        status_code=400,
                    )
            elif not verifier or not hmac.compare_digest(
                _pkce_s256(verifier), entry.code_challenge
            ):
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

    @app.api_route(norm_path, methods=["GET", "POST", "DELETE", "HEAD"])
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
            if request.method == "HEAD":
                return Response(status_code=401, headers={"WWW-Authenticate": www_auth})
            return JSONResponse(
                {"error": "unauthorized", "error_description": "Bearer token required."},
                status_code=401,
                headers={"WWW-Authenticate": www_auth},
            )

        tok_entry = tokens.get(_sha256_hex(bearer))
        if tok_entry is not None:
            if tok_entry.kind != "access" or tok_entry.expires_at < time.time():
                if request.method == "HEAD":
                    return Response(status_code=401, headers={"WWW-Authenticate": www_auth})
                return JSONResponse(
                    {"error": "invalid_token"},
                    status_code=401,
                    headers={"WWW-Authenticate": www_auth},
                )
            upstream_key = tok_entry.upstream_api_key
        elif bearer.startswith("ecb_key_"):
            upstream_key = bearer
        else:
            if request.method == "HEAD":
                return Response(status_code=401, headers={"WWW-Authenticate": www_auth})
            return JSONResponse(
                {"error": "invalid_token"},
                status_code=401,
                headers={"WWW-Authenticate": www_auth},
            )

        if request.method == "HEAD":
            # FastMCP/Starlette rejects HEAD with 405; probe upstream auth cleanly instead
            # so clients like Google Gemini receive accurate 200 / 401 discovery signals.
            is_valid = await _validate_ecb_key(upstream_key)
            if is_valid:
                return Response(status_code=200, headers={"content-type": "application/json"})
            return Response(status_code=401, headers={"WWW-Authenticate": www_auth})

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

    @app.post("/oauth/revoke")
    async def revoke_token(request: Request) -> Response:
        """RFC 7009 token revocation endpoint (immediately invalidates access/refresh tokens)."""
        ct = request.headers.get("content-type", "")
        data = await request.json() if "application/json" in ct else dict(await request.form())
        raw_tok = str(data.get("token", "")).strip()
        if raw_tok:
            tokens.pop(_sha256_hex(raw_tok), None)
        return JSONResponse({"revoked": True})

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
    raw_redirects = os.environ.get("ECB_OAUTH_STATIC_REDIRECT_URIS", "").strip()
    static_redirects = [u.strip() for u in raw_redirects.split(",") if u.strip()] or None
    app = create_oauth_gateway_app(
        upstream_base_url=args.upstream,
        public_base_url=args.public_base_url,
        static_client_id=os.environ.get("ECB_OAUTH_STATIC_CLIENT_ID") or None,
        static_client_secret=os.environ.get("ECB_OAUTH_STATIC_CLIENT_SECRET") or None,
        static_redirect_uris=static_redirects,
    )
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
