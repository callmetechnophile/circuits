"""REST API router and self-contained offline Copy-Paste Web UI for ECB M8 Connections."""

from __future__ import annotations

import hmac
import html
import secrets
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from apps.api.oauth_gateway import _is_direct_loopback, load_or_create_loopback_secret
from ecb.domain.enums import Role
from ecb.m8.models import ConnectionProfileCreate
from ecb.m8.registry import PLATFORM_REGISTRY
from ecb.security.context import CallerContext

_HTML_PATH = Path(__file__).with_name("connections.html")
_CSRF_COOKIE = "circuit_approve_csrf"
_ALLOWED_APPROVE_ROLES = frozenset({"reader", "agent"})


class VerifyRequest(BaseModel):
    target_url: str | None = None
    probe_api_key: str | None = None


def build_connections_router(get_caller_fn: Any) -> APIRouter:
    """Create the authenticated `/api/v1/connections/*` router delegating to ServiceContainer."""
    router = APIRouter(prefix="/api/v1/connections", tags=["connections-m8"])

    @router.get("/platforms")
    def list_platforms(request: Request) -> dict[str, Any]:
        get_caller_fn(request)
        svc = request.app.state.container
        items = [p.model_dump(mode="json") for p in svc.connections.list_platforms()]
        return {"platforms": items, "total": len(items)}

    @router.get("/matrix")
    def compatibility_matrix(request: Request) -> dict[str, Any]:
        get_caller_fn(request)
        svc = request.app.state.container
        return dict(svc.connections.compatibility_matrix())

    @router.get("/platforms/{platform_id}/preview")
    def preview_artifact(
        platform_id: str,
        request: Request,
        label: str = "ECB",
        tunnel_id: str | None = None,
        public_mcp_url: str | None = None,
    ) -> dict[str, Any]:
        get_caller_fn(request)
        svc = request.app.state.container
        artifact = svc.connections.preview_artifact(
            platform_id,
            label=label,
            tunnel_id=tunnel_id,
            public_mcp_url=public_mcp_url,
        )
        return dict(artifact.model_dump(mode="json"))

    @router.get("/profiles")
    def list_profiles(request: Request) -> dict[str, Any]:
        caller: CallerContext = get_caller_fn(request)
        svc = request.app.state.container
        items = [p.model_dump(mode="json") for p in svc.connections.list_profiles(caller)]
        return {"profiles": items}

    @router.post("/profiles", status_code=201)
    def create_profile(payload: ConnectionProfileCreate, request: Request) -> dict[str, Any]:
        caller: CallerContext = get_caller_fn(request)
        svc = request.app.state.container
        profile, plaintext_key, artifact = svc.connections.create_profile(caller, payload)
        return {
            "profile": profile.model_dump(mode="json"),
            "api_key_once": plaintext_key,
            "artifact": artifact.model_dump(mode="json"),
        }

    @router.get("/profiles/{profile_id}")
    def get_profile(profile_id: str, request: Request) -> dict[str, Any]:
        caller: CallerContext = get_caller_fn(request)
        svc = request.app.state.container
        profile = svc.connections.get_profile(caller, profile_id)
        artifact = svc.connections.get_profile_artifact(caller, profile_id)
        return {
            "profile": profile.model_dump(mode="json"),
            "artifact": artifact.model_dump(mode="json"),
        }

    @router.post("/profiles/{profile_id}/rotate")
    def rotate_profile(profile_id: str, request: Request) -> dict[str, Any]:
        caller: CallerContext = get_caller_fn(request)
        svc = request.app.state.container
        profile, new_key = svc.connections.rotate_profile_key(caller, profile_id)
        return {
            "profile": profile.model_dump(mode="json"),
            "api_key_once": new_key,
        }

    @router.post("/profiles/{profile_id}/revoke")
    def revoke_profile(profile_id: str, request: Request) -> dict[str, Any]:
        caller: CallerContext = get_caller_fn(request)
        svc = request.app.state.container
        return dict(svc.connections.revoke_profile(caller, profile_id).model_dump(mode="json"))

    @router.post("/profiles/{profile_id}/verify")
    async def verify_profile(
        profile_id: str, payload: VerifyRequest, request: Request
    ) -> dict[str, Any]:
        caller: CallerContext = get_caller_fn(request)
        svc = request.app.state.container
        result = await svc.connections.verify_connection(
            caller,
            profile_id,
            target_url=payload.target_url,
            probe_api_key=payload.probe_api_key,
        )
        return dict(result.model_dump(mode="json"))

    return router


def render_connections_ui() -> HTMLResponse:
    """Serve the self-contained offline Copy-Paste Connections Web UI."""
    return HTMLResponse(content=_HTML_PATH.read_text(encoding="utf-8"))


def build_local_approve_router(
    *,
    gateway_local_url: str = "http://127.0.0.1:8050",
    loopback_secret: str | None = None,
) -> APIRouter:
    """Loopback-only one-click OAuth approval UI (never exposed via the public tunnel)."""
    router = APIRouter(tags=["oauth-local-approve"])
    gw_url = gateway_local_url.rstrip("/")

    def _get_secret() -> str:
        return loopback_secret or load_or_create_loopback_secret()

    def _local_admin() -> CallerContext:
        return CallerContext(
            client_id="local-oauth-approver",
            origin="local",
            roles=frozenset({Role.ADMIN}),
            is_admin=True,
        )

    @router.get("/connections/approve", include_in_schema=False)
    def approve_page(
        request: Request,
        req: str = Query(...),
        pair: str = Query(...),
        client: str = Query("MCP Client"),
        platform: str = Query("generic-http"),
        redirect: str = Query(""),
        scope: str = Query("ecb:read ecb:write"),
    ) -> Response:
        if not _is_direct_loopback(request):
            return JSONResponse({"error": "loopback_only"}, status_code=403)
        svc = request.app.state.container
        projects = [p for p in svc.projects.list_projects(_local_admin()) if not p.is_archived]
        csrf = secrets.token_urlsafe(24)
        proj_boxes = "".join(
            f'<label class="row"><input type="checkbox" name="project_ids" '
            f'value="{html.escape(p.id, quote=True)}" checked/> '
            f'<span>{html.escape(p.name)} <code>{html.escape(p.slug)}</code></span></label>'
            for p in projects
        ) or '<p class="muted">No active projects found.</p>'
        page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/>
<title>Approve CIRCUIT Connection</title>
<style>body{{font-family:system-ui,sans-serif;background:#0b0e14;color:#e6edf3;padding:40px;}}
.box{{max-width:500px;margin:0 auto;background:#131823;border:1px solid #263042;
border-radius:10px;padding:24px;}}
.pair{{background:#0f1d2e;border:1px solid #1f6feb;border-radius:6px;padding:10px;
margin:12px 0;text-align:center;font-size:13px;}}
.pair strong{{font-family:ui-monospace,monospace;font-size:18px;color:#79c0ff;}}
.row{{display:flex;align-items:center;gap:8px;padding:6px 0;font-size:13px;}}
select{{width:100%;padding:8px;background:#0b0e14;color:#e6edf3;border:1px solid #263042;
border-radius:6px;margin:6px 0 14px;}}
code{{background:#1c2331;color:#79c0ff;padding:1px 5px;border-radius:4px;font-size:11px;}}
button{{width:100%;padding:12px;background:#238636;color:#fff;border:none;
border-radius:6px;font-weight:600;font-size:14px;cursor:pointer;margin-top:12px;}}
button:hover{{background:#2ea043;}}
.muted{{color:#93a1b5;font-size:12px;word-break:break-all;margin:4px 0;}}</style></head>
<body><div class="box">
<div style="display:flex;align-items:center;gap:12px;margin-bottom:10px;">
<img src="https://raw.githubusercontent.com/callmetechnophile/circuit/main/plugin/assets/circuit-logo.png"
 width="40" height="40" alt="CIRCUIT Logo" style="border-radius:6px;"/>
<h2 style="margin:0;">Approve CIRCUIT Connection</h2></div>
<p>Client: <strong>{html.escape(client)}</strong></p>
<p class="muted">Callback: {html.escape(redirect)}</p>
<p class="muted">Scope: {html.escape(scope)}</p>
<div class="pair">Verify this matches the consent page:<br/>
<strong>{html.escape(pair.upper())}</strong></div>
<form method="post" action="/connections/approve">
<input type="hidden" name="csrf_token" value="{html.escape(csrf, quote=True)}"/>
<input type="hidden" name="req_id" value="{html.escape(req, quote=True)}"/>
<input type="hidden" name="pairing_code" value="{html.escape(pair.upper(), quote=True)}"/>
<input type="hidden" name="client_name" value="{html.escape(client, quote=True)}"/>
<input type="hidden" name="platform_id" value="{html.escape(platform, quote=True)}"/>
<label><strong>Access Role</strong></label>
<select name="role">
<option value="agent" selected>Agent (read + create handoffs/reports)</option>
<option value="reader">Reader (read-only)</option>
</select>
<label><strong>Allowed Projects</strong></label>
{proj_boxes}
<p class="muted">A fresh least-privilege, revocable key is created automatically in the
background and never enters your browser, clipboard, or logs.</p>
<button type="submit">Approve &amp; Connect</button>
</form></div></body></html>"""
        resp = HTMLResponse(page)
        resp.set_cookie(_CSRF_COOKIE, csrf, httponly=True, samesite="strict")
        return resp

    @router.post("/connections/approve", include_in_schema=False)
    async def approve_submit(
        request: Request,
        csrf_token: str = Form(...),
        req_id: str = Form(...),
        pairing_code: str = Form(...),
        client_name: str = Form("MCP Client"),
        platform_id: str = Form("generic-http"),
        role: str = Form("agent"),
        project_ids: list[str] = Form(default=[]),
    ) -> Response:
        if not _is_direct_loopback(request):
            return JSONResponse({"error": "loopback_only"}, status_code=403)
        cookie_csrf = request.cookies.get(_CSRF_COOKIE, "")
        if not cookie_csrf or not hmac.compare_digest(cookie_csrf, csrf_token):
            return HTMLResponse("<h3>CSRF check failed. Reload the consent page.</h3>", 403)
        if role not in _ALLOWED_APPROVE_ROLES:
            return HTMLResponse("<h3>Invalid role selected.</h3>", 400)
        svc = request.app.state.container
        admin = _local_admin()
        valid_projects = {
            p.id for p in svc.projects.list_projects(admin) if not p.is_archived
        }
        selected = [pid for pid in project_ids if pid in valid_projects]
        if not selected:
            return HTMLResponse("<h3>Select at least one active project.</h3>", 400)
        safe_platform = platform_id if platform_id in PLATFORM_REGISTRY else "generic-http"
        prof, raw_key, _ = svc.connections.create_profile(
            admin,
            ConnectionProfileCreate(
                platform_id=safe_platform,
                label=f"{client_name} (One-Click OAuth)",
                project_ids=selected,
                role=Role(role),
            ),
        )
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(
                    f"{gw_url}/oauth/internal/approve",
                    headers={"X-Circuit-Loopback-Secret": _get_secret()},
                    json={
                        "req_id": req_id.strip(),
                        "pairing_code": pairing_code.strip().upper(),
                        "ecb_api_key": raw_key,
                    },
                )
        except Exception:
            svc.connections.revoke_profile(admin, prof.id)
            return HTMLResponse(
                "<h3>Could not reach local OAuth gateway. Confirm it is running.</h3>", 502
            )
        if r.status_code != 200:
            svc.connections.revoke_profile(admin, prof.id)
            return HTMLResponse(
                "<h3>Approval expired or pairing code mismatch. Retry from the AI platform.</h3>",
                400,
            )
        redirect_url = str(r.json()["redirect_url"])
        resp = RedirectResponse(redirect_url, status_code=302)
        resp.delete_cookie(_CSRF_COOKIE)
        return resp

    return router
