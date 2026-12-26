"""Integration tests for Google Gemini Connected Apps (OAuth 2.0 confidential client + /mcp)."""

from __future__ import annotations

import base64
import hashlib
import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from apps.api.app import create_app
from apps.api.oauth_gateway import create_oauth_gateway_app
from ecb.config import Settings
from ecb.domain.enums import RecordState, Role
from ecb.domain.models import ContextRecordCreate, DecisionCreate, DecisionTransition, ProjectCreate
from ecb.security.context import CallerContext
from ecb.services.container import build_container

pytestmark = [pytest.mark.surrealdb]

_GEMINI_REDIRECT = "https://vertexaisearch.cloud.google.com/oauth-redirect"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _s256(verifier: str) -> str:
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )


@contextmanager
def _run_uvicorn(app: Any, port: int) -> Iterator[str]:
    cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(cfg)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        try:
            r = httpx.get(f"{base}/health", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    try:
        yield base
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


@pytest.mark.asyncio
async def test_gemini_connected_apps_static_oauth_full_lifecycle_and_revocation(
    surreal_settings: Settings, admin_caller: CallerContext
) -> None:
    svc = build_container(surreal_settings)
    try:
        p1 = svc.projects.register(admin_caller, ProjectCreate(slug="gem-p1", name="Gemini One"))
        p2 = svc.projects.register(admin_caller, ProjectCreate(slug="gem-p2", name="Gemini Two"))
        svc.context.publish(
            admin_caller,
            ContextRecordCreate(
                project_id=p1.id,
                key="arch/gemini",
                title="Gemini Transport Rule",
                content="Streamable HTTP only over HTTPS; SurrealDB private on loopback.",
            ),
        )
        dec = svc.decisions.create(
            admin_caller,
            DecisionCreate(
                project_id=p1.id,
                key="ADR-GEM-1",
                title="Loopback DB",
                rationale="Keep SurrealDB private.",
            ),
        )
        for rev, st in (
            (1, RecordState.PROPOSED),
            (2, RecordState.APPROVED),
            (3, RecordState.FROZEN),
        ):
            dec = svc.decisions.transition(
                admin_caller, dec.id, DecisionTransition(expected_revision=rev, target_state=st)
            )
        _, gem_key = svc.auth.issue_credential(
            admin_caller, client_id="gemini-agent", label="Gemini Agent", is_admin=False
        )
        svc.auth.grant_membership(
            admin_caller, project_id=p1.id, client_id="gemini-agent", role=Role.AGENT
        )

        client_id = "gemini-circuit-client"
        client_secret = "gemini-test-secret-0123456789abcdef"

        api_port = _free_port()
        gw_port = _free_port()
        api_cfg = surreal_settings.model_copy(
            update={"api_host": "127.0.0.1", "api_port": api_port, "mcp_path": "/mcp"}
        )
        api_app = create_app(
            api_cfg, container=svc, mount_mcp=True, allowed_hosts=["127.0.0.1", "localhost"]
        )
        gw_app = create_oauth_gateway_app(
            upstream_base_url=f"http://127.0.0.1:{api_port}",
            public_base_url="https://circuit-gemini.example.org",
            mcp_path="/mcp",
            static_client_id=client_id,
            static_client_secret=client_secret,
            static_redirect_uris=[_GEMINI_REDIRECT],
        )

        with _run_uvicorn(api_app, api_port), _run_uvicorn(gw_app, gw_port) as gw_base:
            async with httpx.AsyncClient(timeout=10.0) as client:
                # 1. Internal routes hidden publicly; RFC 8414 exposes revocation endpoint
                assert (await client.get(f"{gw_base}/api/v1/projects")).status_code == 404
                meta = (
                    await client.get(f"{gw_base}/.well-known/oauth-authorization-server")
                ).json()
                assert "client_secret_basic" in meta["token_endpoint_auth_methods_supported"]
                assert meta["revocation_endpoint"].endswith("/oauth/revoke")

                # 2. Wrong redirect URI rejected
                bad_redir = await client.get(
                    f"{gw_base}/oauth/authorize",
                    params={
                        "response_type": "code",
                        "client_id": client_id,
                        "redirect_uri": "https://attacker.example/cb",
                    },
                )
                assert bad_redir.status_code == 400

                # 3. Confidential client consent (no PKCE required, still supported)
                auth_r = await client.post(
                    f"{gw_base}/oauth/authorize",
                    follow_redirects=False,
                    data={
                        "client_id": client_id,
                        "redirect_uri": _GEMINI_REDIRECT,
                        "state": "gem-state",
                        "ecb_api_key": gem_key,
                    },
                )
                assert auth_r.status_code == 302
                code = parse_qs(urlparse(auth_r.headers["location"]).query)["code"][0]

                # 4. Bad client_secret rejected (401)
                bad_tok = await client.post(
                    f"{gw_base}/oauth/token",
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": _GEMINI_REDIRECT,
                        "client_id": client_id,
                        "client_secret": "wrong-secret",
                    },
                )
                assert bad_tok.status_code == 401

                # 5. Valid HTTP Basic auth exchanges code cleanly
                basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
                tok_r = await client.post(
                    f"{gw_base}/oauth/token",
                    headers={"Authorization": f"Basic {basic}"},
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": _GEMINI_REDIRECT,
                    },
                )
                assert tok_r.status_code == 200
                access_token = tok_r.json()["access_token"]

            # 6. Full Streamable HTTP MCP reads, authorized write, isolation & frozen rejection
            async with (
                httpx.AsyncClient(
                    headers={"Authorization": f"Bearer {access_token}"}, timeout=15.0
                ) as hc,
                streamable_http_client(f"{gw_base}/mcp", http_client=hc) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                init = await session.initialize()
                assert init.serverInfo.name == "engineering-context-bridge"
                tools = await session.list_tools()
                assert len(tools.tools) == 37

                plist = json.loads((await session.call_tool("project_list", {})).content[0].text)
                assert [p["id"] for p in plist["projects"]] == [p1.id]

                assert (await session.call_tool("project_get", {"project_id": p2.id})).isError

                c_res = await session.call_tool(
                    "context_search", {"project_id": p1.id, "query": "SurrealDB"}
                )
                assert len(json.loads(c_res.content[0].text)["records"]) == 1

                d_res = await session.call_tool("decision_list", {"project_id": p1.id})
                assert len(json.loads(d_res.content[0].text)["decisions"]) == 1

                cf_res = await session.call_tool("conflict_list", {"project_id": p1.id})
                assert json.loads(cf_res.content[0].text)["conflicts"] == []

                ho = await session.call_tool(
                    "handoff_create",
                    {
                        "project_id": p1.id,
                        "title": "Gemini Handoff",
                        "summary": "Created through Gemini Connected Apps OAuth 2.0 flow.",
                    },
                )
                assert not ho.isError

                bad_tr = await session.call_tool(
                    "decision_transition",
                    {"decision_id": dec.id, "expected_revision": 4, "target_state": "DRAFT"},
                )
                assert bad_tr.isError

            # 7. RFC 7009 token revocation immediately invalidates access token (401)
            async with httpx.AsyncClient(timeout=10.0) as client:
                rev = await client.post(
                    f"{gw_base}/oauth/revoke", data={"token": access_token}
                )
                assert rev.status_code == 200
                after = await client.post(
                    f"{gw_base}/mcp",
                    headers={"Authorization": f"Bearer {access_token}"},
                    json={},
                )
                assert after.status_code == 401
    finally:
        svc.close()
