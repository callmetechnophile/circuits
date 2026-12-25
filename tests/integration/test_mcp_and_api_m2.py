"""Integration and protocol tests for M2 FastAPI API and MCP server."""

from __future__ import annotations

import json
import sys
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.memory import create_connected_server_and_client_session

from apps.api.app import create_app
from apps.mcp.server import create_mcp_server
from ecb.config import Settings
from ecb.domain.enums import RecordState, Role
from ecb.domain.models import ProjectCreate
from ecb.security.context import CallerContext
from ecb.services.container import ServiceContainer, build_container


def _make_container(surreal_settings: Settings, *, auth_enabled: bool = True) -> ServiceContainer:
    settings = surreal_settings.model_copy(update={"auth_enabled": auth_enabled})
    return build_container(settings)


def _seed_clients(container: ServiceContainer, admin_caller: CallerContext) -> dict[str, Any]:
    p1 = container.projects.register(
        admin_caller, ProjectCreate(slug="proj-one", name="Project One")
    )
    p2 = container.projects.register(
        admin_caller, ProjectCreate(slug="proj-two", name="Project Two")
    )
    _, key_admin = container.auth.issue_credential(
        admin_caller, client_id="svc-admin", label="Admin Key", is_admin=True
    )
    _, key_p1 = container.auth.issue_credential(
        admin_caller, client_id="svc-p1", label="P1 Agent Key", is_admin=False
    )
    container.auth.grant_membership(
        admin_caller, project_id=p1.id, client_id="svc-p1", role=Role.AGENT
    )
    return {"p1": p1, "p2": p2, "key_admin": key_admin, "key_p1": key_p1}


def test_api_health_ready_auth_and_isolation(
    surreal_settings: Settings, admin_caller: CallerContext
) -> None:
    container = _make_container(surreal_settings)
    try:
        seeded = _seed_clients(container, admin_caller)
        app = create_app(
            container.settings,
            container=container,
            mount_mcp=True,
            allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        )
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
            assert client.get("/ready").status_code == 200

            # Missing / invalid auth rejected on both REST and /mcp
            assert client.get("/api/v1/projects").status_code == 401
            assert client.post("/mcp", json={}).status_code == 401
            assert (
                client.get(
                    "/api/v1/projects", headers={"Authorization": "Bearer ecb_key_invalid_0000"}
                ).status_code
                == 401
            )

            h_p1 = {"Authorization": f"Bearer {seeded['key_p1']}"}
            h_admin = {"Authorization": f"Bearer {seeded['key_admin']}"}

            # Scoped project listing & isolation
            r = client.get("/api/v1/projects", headers=h_p1)
            assert r.status_code == 200
            assert [p["id"] for p in r.json()["projects"]] == [seeded["p1"].id]
            assert "x-request-id" in r.headers

            # Cross-project access rejected with 403
            r_cross = client.get(f"/api/v1/projects/{seeded['p2'].id}", headers=h_p1)
            assert r_cross.status_code == 403
            assert r_cross.json()["error"]["code"] == "FORBIDDEN"

            # Create context in p1, search in p1, fail invalid UUID
            r_ctx = client.post(
                f"/api/v1/projects/{seeded['p1'].id}/context",
                headers=h_p1,
                json={
                    "project_id": seeded["p1"].id,
                    "key": "api/note",
                    "title": "API Note",
                    "content": "FastAPI middleware enforces auth.",
                },
            )
            assert r_ctx.status_code == 201
            r_search = client.get(
                f"/api/v1/projects/{seeded['p1'].id}/context/search?q=middleware",
                headers=h_p1,
            )
            assert r_search.status_code == 200
            assert len(r_search.json()["records"]) == 1

            # Validation mismatch rejected
            r_bad = client.post(
                f"/api/v1/projects/{seeded['p1'].id}/context",
                headers=h_p1,
                json={
                    "project_id": seeded["p2"].id,
                    "key": "mismatch",
                    "title": "Mismatch",
                    "content": "Body",
                },
            )
            assert r_bad.status_code == 400

            # Revoked credential immediately rejected
            container.auth.revoke_credential(admin_caller, "svc-p1")
            assert client.get("/api/v1/projects", headers=h_p1).status_code == 401

            # Admin still works and sees audit history
            r_audit = client.get(f"/api/v1/audit?project_id={seeded['p1'].id}", headers=h_admin)
            assert r_audit.status_code == 200
            assert len(r_audit.json()["events"]) >= 2

            # Streamable HTTP /mcp accepts authenticated JSON-RPC initialize & tools/list
            r_mcp = client.post(
                "/mcp",
                headers={
                    **h_admin,
                    "Accept": "application/json, text/event-stream",
                    "Content-Type": "application/json",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "pytest", "version": "0.1"},
                    },
                },
            )
            assert r_mcp.status_code == 200, r_mcp.text
            assert "engineering-context-bridge" in r_mcp.text
            r_tools = client.post(
                "/mcp",
                headers={
                    **h_admin,
                    "Accept": "application/json, text/event-stream",
                    "Content-Type": "application/json",
                },
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            assert r_tools.status_code == 200, r_tools.text
            assert "project_register" in r_tools.text
    finally:
        container.close()


def test_ready_endpoint_returns_503_when_db_unavailable(
    surreal_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = _make_container(surreal_settings)
    try:
        app = create_app(container.settings, container=container, mount_mcp=False)
        monkeypatch.setattr(container.surreal_db, "health_check", lambda: False)
        with TestClient(app) as client:
            r = client.get("/ready")
            assert r.status_code == 503
            assert r.json()["status"] == "not_ready"
    finally:
        container.close()


@pytest.mark.asyncio
async def test_mcp_protocol_discover_and_invoke_tools(
    surreal_settings: Settings, admin_caller: CallerContext
) -> None:
    container = _make_container(surreal_settings)
    try:
        mcp_server = create_mcp_server(
            container,
            default_caller_factory=lambda: admin_caller,
            allowed_hosts=["127.0.0.1", "localhost"],
        )
        async with create_connected_server_and_client_session(mcp_server) as session:
            tools_resp = await session.list_tools()
            tool_names = {t.name for t in tools_resp.tools}
            assert {
                "project_list",
                "project_register",
                "project_get",
                "project_update",
                "context_publish",
                "context_revise",
                "context_get",
                "context_search",
                "context_history",
                "spec_publish",
                "spec_get",
                "spec_transition",
                "spec_supersede",
                "decision_create",
                "decision_get",
                "decision_transition",
                "decision_supersede",
                "audit_query",
            }.issubset(tool_names)

            # Register project -> publish context -> search -> spec freeze -> supersede
            reg = await session.call_tool(
                "project_register", {"slug": "mcp-proj", "name": "MCP Test Project"}
            )
            assert not reg.isError
            proj = json.loads(reg.content[0].text)

            pub = await session.call_tool(
                "context_publish",
                {
                    "project_id": proj["id"],
                    "key": "design/mcp",
                    "title": "MCP Design",
                    "content": "Official FastMCP SDK over stdio and Streamable HTTP.",
                },
            )
            assert not pub.isError

            found = await session.call_tool(
                "context_search", {"project_id": proj["id"], "query": "FastMCP"}
            )
            assert not found.isError
            assert len(json.loads(found.content[0].text)["records"]) == 1

            dec = await session.call_tool(
                "decision_create",
                {
                    "project_id": proj["id"],
                    "key": "ADR-MCP",
                    "title": "Use official SDK",
                    "rationale": "Avoid custom JSON-RPC framing",
                },
            )
            assert not dec.isError
            d_obj = json.loads(dec.content[0].text)
            for rev, target in [(1, "PROPOSED"), (2, "APPROVED"), (3, "FROZEN")]:
                tr = await session.call_tool(
                    "decision_transition",
                    {
                        "decision_id": d_obj["id"],
                        "expected_revision": rev,
                        "target_state": target,
                    },
                )
                assert not tr.isError

            # Invalid transition returns explicit MCP tool error
            bad_tr = await session.call_tool(
                "decision_transition",
                {
                    "decision_id": d_obj["id"],
                    "expected_revision": 4,
                    "target_state": RecordState.DRAFT.value,
                },
            )
            assert bad_tr.isError

            # Resources readable
            res_list = await session.list_resources()
            assert any(str(r.uri) == "ecb://projects" for r in res_list.resources)
            res_data = await session.read_resource(f"ecb://project/{proj['id']}/summary")
            summary = json.loads(res_data.contents[0].text)
            assert summary["decision_count"] == 1
            assert summary["context_count"] == 1
    finally:
        container.close()


@pytest.mark.asyncio
async def test_mcp_stdio_subprocess_startup(surreal_settings: Settings) -> None:
    import os

    env = dict(os.environ)
    env["ECB_SURREALDB_USERNAME"] = surreal_settings.surrealdb_username
    env["ECB_SURREALDB_PASSWORD"] = surreal_settings.surrealdb_password
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m",
            "apps.mcp.main",
            "--transport",
            "stdio",
            "--surreal-url",
            surreal_settings.surrealdb_url,
            "--namespace",
            surreal_settings.surrealdb_namespace,
            "--database",
            surreal_settings.surrealdb_database,
        ],
        env=env,
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert any(t.name == "project_register" for t in tools.tools)
        reg = await session.call_tool(
            "project_register", {"slug": "stdio-smoke", "name": "Stdio Smoke"}
        )
        assert not reg.isError
        listed = await session.call_tool("project_list", {})
        assert not listed.isError
        projects = json.loads(listed.content[0].text)["projects"]
        assert any(p["slug"] == "stdio-smoke" for p in projects)
