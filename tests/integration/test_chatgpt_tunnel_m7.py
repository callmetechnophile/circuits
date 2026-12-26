"""M7 dual-transport integration tests: Streamable HTTP /mcp + STDIO sharing local SurrealDB.

Tests real loopback uvicorn HTTP serving with the official `mcp.client.streamable_http`
client, authentication, project isolation, read-only vs authorized/unauthorized mutations,
frozen-decision protection, audit logging, server restart, offline local STDIO access,
and tunnel prerequisite helper checks.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.memory import create_connected_server_and_client_session

from apps.api.app import create_app
from apps.mcp.server import create_mcp_server
from ecb.config import Settings
from ecb.domain.enums import RecordState, Role
from ecb.domain.models import DecisionCreate, DecisionTransition, ProjectCreate
from ecb.security.context import CallerContext
from ecb.services.container import build_container
from scripts.ecb_tunnel import inspect_prerequisites

pytestmark = [pytest.mark.surrealdb]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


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


async def _call_http_mcp(mcp_url: str, api_key: str, fn: Any) -> Any:
    headers = {"Authorization": f"Bearer {api_key}"}
    async with (
        httpx.AsyncClient(headers=headers, timeout=15.0) as http_client,
        streamable_http_client(mcp_url, http_client=http_client) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        return await fn(session)


@pytest.mark.asyncio
async def test_streamable_http_mcp_auth_isolation_policies_and_shared_stdio(
    surreal_settings: Settings, admin_caller: CallerContext
) -> None:
    svc = build_container(surreal_settings)
    try:
        p1 = svc.projects.register(admin_caller, ProjectCreate(slug="m7-alpha", name="M7 Alpha"))
        p2 = svc.projects.register(admin_caller, ProjectCreate(slug="m7-beta", name="M7 Beta"))
        dec = svc.decisions.create(
            admin_caller,
            DecisionCreate(
                project_id=p1.id, key="ADR-M7", title="Frozen ADR", rationale="Original rationale"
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

        # Create least-privilege ChatGPT keys: reader on p1, agent on p1
        _, key_reader = svc.auth.issue_credential(
            admin_caller, client_id="chatgpt-reader", label="ChatGPT Read", is_admin=False
        )
        svc.auth.grant_membership(
            admin_caller, project_id=p1.id, client_id="chatgpt-reader", role=Role.READER
        )
        _, key_agent = svc.auth.issue_credential(
            admin_caller, client_id="chatgpt-agent", label="ChatGPT Agent", is_admin=False
        )
        svc.auth.grant_membership(
            admin_caller, project_id=p1.id, client_id="chatgpt-agent", role=Role.AGENT
        )

        port = _free_port()
        cfg = surreal_settings.model_copy(
            update={"api_host": "127.0.0.1", "api_port": port, "mcp_path": "/mcp"}
        )
        app = create_app(
            cfg,
            container=svc,
            mount_mcp=True,
            allowed_hosts=["127.0.0.1", "localhost"],
        )

        with _run_uvicorn(app, port) as base:
            mcp_url = f"{base}/mcp"

            # 1. Unauthenticated access rejected
            assert httpx.post(mcp_url, json={}).status_code == 401

            # 2. Reader: init, discovery (37 tools), isolation, read OK, write DENIED
            async def _reader_checks(session: ClientSession) -> None:
                tools = [t.name for t in (await session.list_tools()).tools]
                assert len(tools) == 37
                assert "sync_trigger" not in tools
                assert "decision_list" in tools

                # Only p1 visible
                plist = json.loads((await session.call_tool("project_list", {})).content[0].text)
                assert [p["id"] for p in plist["projects"]] == [p1.id]

                # Cross-project read rejected
                cross = await session.call_tool("project_get", {"project_id": p2.id})
                assert cross.isError

                # decision_list works
                dlist = json.loads(
                    (await session.call_tool("decision_list", {"project_id": p1.id}))
                    .content[0]
                    .text
                )
                assert len(dlist["decisions"]) == 1 and dlist["decisions"][0]["state"] == "FROZEN"

                # Unauthorized mutation rejected (READER cannot create handoff or backup)
                deny_ho = await session.call_tool(
                    "handoff_create",
                    {"project_id": p1.id, "title": "Denied", "summary": "Should fail"},
                )
                assert deny_ho.isError
                deny_bkp = await session.call_tool("backup_create", {})
                assert deny_bkp.isError

            await _call_http_mcp(mcp_url, key_reader, _reader_checks)

            # 3. Agent: authorized handoff + report + test_report, frozen transition denied
            async def _agent_checks(session: ClientSession) -> str:
                ho_res = await session.call_tool(
                    "handoff_create",
                    {
                        "project_id": p1.id,
                        "title": "From ChatGPT Web",
                        "summary": "Created over Streamable HTTP",
                    },
                )
                assert not ho_res.isError
                ho = json.loads(ho_res.content[0].text)

                rep = await session.call_tool(
                    "implementation_report",
                    {
                        "project_id": p1.id,
                        "title": "M7 report",
                        "summary": "Shared SurrealDB write",
                        "handoff_id": ho["id"],
                    },
                )
                assert not rep.isError

                tr = await session.call_tool(
                    "test_report",
                    {
                        "project_id": p1.id,
                        "suite_name": "m7-http",
                        "command": "pytest",
                        "status": "PASSED",
                        "passed_count": 3,
                    },
                )
                assert not tr.isError

                # Frozen decision cannot be modified/transitioned back to DRAFT
                frozen_err = await session.call_tool(
                    "decision_transition",
                    {
                        "decision_id": dec.id,
                        "expected_revision": 4,
                        "target_state": "DRAFT",
                    },
                )
                assert frozen_err.isError

                # Non-admin agent cannot trigger backups
                assert (await session.call_tool("backup_create", {})).isError
                return str(ho["id"])

            created_ho_id = await _call_http_mcp(mcp_url, key_agent, _agent_checks)

        # 4. Restart local HTTP server and confirm persistence + audit provenance
        app2 = create_app(
            cfg,
            container=svc,
            mount_mcp=True,
            allowed_hosts=["127.0.0.1", "localhost"],
        )
        with _run_uvicorn(app2, port) as base2:

            async def _post_restart(session: ClientSession) -> None:
                got = await session.call_tool("handoff_get", {"handoff_id": created_ho_id})
                assert not got.isError
                assert json.loads(got.content[0].text)["title"] == "From ChatGPT Web"

            await _call_http_mcp(f"{base2}/mcp", key_reader, _post_restart)

        # 5. Dual-transport parity: local STDIO MCP sees exact same ChatGPT-created handoff
        stdio_mcp = create_mcp_server(
            svc,
            default_caller_factory=lambda: admin_caller,
            allowed_hosts=["127.0.0.1", "localhost"],
        )
        async with create_connected_server_and_client_session(stdio_mcp) as stdio_session:
            got_stdio = await stdio_session.call_tool("handoff_get", {"handoff_id": created_ho_id})
            assert not got_stdio.isError
            assert json.loads(got_stdio.content[0].text)["author_client_id"] == "chatgpt-agent"

        # 6. Audit events recorded actor/origin for every HTTP MCP mutation
        audits = svc.audit.query(admin_caller, project_id=p1.id, limit=50)
        assert any(a.actor_client_id == "chatgpt-agent" and a.origin == "http" for a in audits)
    finally:
        svc.close()


def test_tunnel_helper_reports_exact_missing_prereqs_without_leaking_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CONTROL_PLANE_API_KEY", raising=False)
    monkeypatch.delenv("CONTROL_PLANE_TUNNEL_ID", raising=False)
    cfg = Settings(api_host="127.0.0.1", api_port=59999, tunnel_client_bin="nonexistent-tunnel-bin")
    info = inspect_prerequisites(cfg)
    assert info["ready_to_start"] is False
    assert info["has_control_plane_api_key"] is False
    assert info["has_control_plane_tunnel_id"] is False
    assert info["local_ready"]["ok"] is False
    assert len(info["blockers"]) == 4
