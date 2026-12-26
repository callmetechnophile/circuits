"""Integration tests for ECB M8 minimal public OAuth 2.1 + /mcp-only gateway."""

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
from ecb.domain.enums import Role
from ecb.domain.models import ProjectCreate
from ecb.security.context import CallerContext
from ecb.services.container import build_container

pytestmark = [pytest.mark.surrealdb]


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
async def test_oauth_gateway_route_isolation_dcr_pkce_and_mcp_proxy(
    surreal_settings: Settings, admin_caller: CallerContext
) -> None:
    svc = build_container(surreal_settings)
    try:
        p1 = svc.projects.register(admin_caller, ProjectCreate(slug="oauth-p1", name="OAuth P1"))
        svc.projects.register(admin_caller, ProjectCreate(slug="oauth-p2", name="OAuth P2"))
        _, scoped_key = svc.auth.issue_credential(
            admin_caller, client_id="oauth-reader", label="OAuth Reader", is_admin=False
        )
        svc.auth.grant_membership(
            admin_caller, project_id=p1.id, client_id="oauth-reader", role=Role.READER
        )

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
            public_base_url="https://oauth-test.example.org",
            mcp_path="/mcp",
        )

        with _run_uvicorn(api_app, api_port), _run_uvicorn(gw_app, gw_port) as gw_base:
            async with httpx.AsyncClient(timeout=10.0) as client:
                # 1. Strict route allowlist: internal API, docs, UI all 404
                for blocked in (
                    "/api/v1/projects",
                    "/api/v1/connections/profiles",
                    "/docs",
                    "/openapi.json",
                    "/connections",
                    "/admin/credentials/x/revoke",
                ):
                    assert (await client.get(f"{gw_base}{blocked}")).status_code == 404

                # 2. RFC 9728 & RFC 8414 metadata
                pr = (
                    await client.get(f"{gw_base}/.well-known/oauth-protected-resource/mcp")
                ).json()
                assert pr["resource"] == "https://oauth-test.example.org/mcp"
                as_meta = (
                    await client.get(f"{gw_base}/.well-known/oauth-authorization-server")
                ).json()
                assert as_meta["code_challenge_methods_supported"] == ["S256"]

                # 3. Unauthenticated /mcp returns 401 with resource_metadata challenge
                # (including HEAD probes used by Google Gemini discovery, never 405).
                r_unauth = await client.post(f"{gw_base}/mcp", json={})
                assert r_unauth.status_code == 401
                assert "resource_metadata=" in r_unauth.headers.get("www-authenticate", "")
                r_head_unauth = await client.head(f"{gw_base}/mcp")
                assert r_head_unauth.status_code == 401
                assert "resource_metadata=" in r_head_unauth.headers.get("www-authenticate", "")
                assert r_head_unauth.content == b""

                # 4. DCR rejects insecure HTTP non-loopback redirect URI, accepts Claude callback
                bad_reg = await client.post(
                    f"{gw_base}/oauth/register",
                    json={"redirect_uris": ["http://evil.example/cb"]},
                )
                assert bad_reg.status_code == 400
                reg = await client.post(
                    f"{gw_base}/oauth/register",
                    json={
                        "client_name": "Claude Web",
                        "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
                    },
                )
                assert reg.status_code == 201
                cid = reg.json()["client_id"]

                # 5. PKCE S256 consent renders inline retry form on bad keys (preserving OAuth
                #    state and detecting OpenAI sk- keys) and trims quotes/spaces on valid keys.
                verifier = "verifier_secret_value_for_pkce_s256_test_0123456789"
                challenge = _s256(verifier)
                r_sk_key = await client.post(
                    f"{gw_base}/oauth/authorize",
                    data={
                        "client_id": cid,
                        "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
                        "code_challenge": challenge,
                        "state": "xyz",
                        "ecb_api_key": "sk-proj-not-a-circuit-key",
                    },
                )
                assert r_sk_key.status_code == 403
                assert "OpenAI API key" in r_sk_key.text
                assert "ecb_key_" in r_sk_key.text
                assert 'name="state" value="xyz"' in r_sk_key.text
                assert f'name="code_challenge" value="{challenge}"' in r_sk_key.text
                assert "python scripts/circuit_key.py claude-web" in r_sk_key.text

                r_bad_key = await client.post(
                    f"{gw_base}/oauth/authorize",
                    data={
                        "client_id": cid,
                        "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
                        "code_challenge": challenge,
                        "state": "xyz",
                        "ecb_api_key": "ecb_key_wrong_000000",
                    },
                )
                assert r_bad_key.status_code == 403
                assert 'name="state" value="xyz"' in r_bad_key.text

                r_ok = await client.post(
                    f"{gw_base}/oauth/authorize",
                    follow_redirects=False,
                    data={
                        "client_id": cid,
                        "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
                        "code_challenge": challenge,
                        "state": "xyz",
                        "ecb_api_key": f'  "{scoped_key}"  ',
                    },
                )
                assert r_ok.status_code == 302
                qs = parse_qs(urlparse(r_ok.headers["location"]).query)
                assert qs["state"] == ["xyz"]
                code = qs["code"][0]

                # 6. Wrong PKCE verifier rejected; right verifier issues tokens; replay rejected
                r_bad_v = await client.post(
                    f"{gw_base}/oauth/token",
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "code_verifier": "wrong_verifier",
                        "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
                    },
                )
                assert r_bad_v.status_code == 400

                r_tok = await client.post(
                    f"{gw_base}/oauth/token",
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "code_verifier": verifier,
                        "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
                    },
                )
                assert r_tok.status_code == 200
                tok = r_tok.json()
                access_token = tok["access_token"]
                refresh_token = tok["refresh_token"]
                assert access_token.startswith("ecb_oat_")

                r_head_ok = await client.head(
                    f"{gw_base}/mcp", headers={"Authorization": f"Bearer {access_token}"}
                )
                assert r_head_ok.status_code == 200
                assert r_head_ok.content == b""

                r_head_bad = await client.head(
                    f"{gw_base}/mcp", headers={"Authorization": "Bearer ecb_key_wrong_000000"}
                )
                assert r_head_bad.status_code == 401

                r_replay = await client.post(
                    f"{gw_base}/oauth/token",
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "code_verifier": verifier,
                        "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
                    },
                )
                assert r_replay.status_code == 400

                # 7. Refresh token rotates cleanly
                r_ref = await client.post(
                    f"{gw_base}/oauth/token",
                    data={"grant_type": "refresh_token", "refresh_token": refresh_token},
                )
                assert r_ref.status_code == 200
                assert (
                    await client.post(
                        f"{gw_base}/oauth/token",
                        data={"grant_type": "refresh_token", "refresh_token": refresh_token},
                    )
                ).status_code == 400

            # 8. Proxied Streamable HTTP /mcp call with OAuth Bearer token enforces isolation
            async with (
                httpx.AsyncClient(
                    headers={"Authorization": f"Bearer {access_token}"}, timeout=15.0
                ) as http_client,
                streamable_http_client(f"{gw_base}/mcp", http_client=http_client) as (
                    read,
                    write,
                    _,
                ),
                ClientSession(read, write) as session,
            ):
                init = await session.initialize()
                assert init.serverInfo.name == "engineering-context-bridge"
                tools = await session.list_tools()
                assert len(tools.tools) == 37
                plist = json.loads((await session.call_tool("project_list", {})).content[0].text)
                assert [p["id"] for p in plist["projects"]] == [p1.id]

            # 9. Direct ECB Bearer key pass-through also works (Perplexity / Muse / Generic)
            async with (
                httpx.AsyncClient(
                    headers={"Authorization": f"Bearer {scoped_key}"}, timeout=15.0
                ) as http_client,
                streamable_http_client(f"{gw_base}/mcp", http_client=http_client) as (
                    read,
                    write,
                    _,
                ),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                plist = json.loads((await session.call_tool("project_list", {})).content[0].text)
                assert [p["id"] for p in plist["projects"]] == [p1.id]
    finally:
        svc.close()
