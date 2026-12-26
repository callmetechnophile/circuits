"""REST API router and self-contained offline Copy-Paste Web UI for ECB M8 Connections."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from ecb.m8.models import ConnectionProfileCreate
from ecb.security.context import CallerContext

_HTML_PATH = Path(__file__).with_name("connections.html")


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
