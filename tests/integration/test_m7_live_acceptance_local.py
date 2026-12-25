"""Local protocol, security, and dual-transport acceptance tests for ECB M7 (G1-G8).

IMPORTANT: These tests validate local Streamable HTTP `/mcp`, local STDIO subprocess,
local persistent SurrealDB, security negative cases, audit integrity, restart
persistence, and tunnel helper configuration. They DO NOT constitute live OpenAI
control-plane tunnel or live ChatGPT Web end-to-end verification.
"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from apps.api.app import create_app
from ecb.config import Settings
from ecb.domain.enums import OperationType, RecordState, Role
from ecb.domain.models import (
    ContextRecordCreate,
    DecisionCreate,
    DecisionTransition,
    ProjectCreate,
)
from ecb.logging import StructuredJsonFormatter, redact_string, redact_value
from ecb.security.context import CallerContext
from ecb.services.container import build_container
from scripts.ecb_tunnel import inspect_prerequisites

pytestmark = [pytest.mark.surrealdb]

_SECRET_LEAK_PATTERNS = (
    re.compile(r"ecb_key_[A-Za-z0-9_-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"local_surreal\.json", re.IGNORECASE),
    re.compile(r"backup\.key", re.IGNORECASE),
    re.compile(r"CONTROL_PLANE_API_KEY"),
    re.compile(r"ECB_SURREALDB_PASSWORD"),
    re.compile(r"[A-Za-z]:\\Users\\", re.IGNORECASE),
    re.compile(r"ws://127\.0\.0\.1:\d+"),
)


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


async def _with_http_mcp(mcp_url: str, api_key: str, fn: Any) -> Any:
    headers = {"Authorization": f"Bearer {api_key}"}
    async with (
        httpx.AsyncClient(headers=headers, timeout=15.0) as http_client,
        streamable_http_client(mcp_url, http_client=http_client) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        init = await session.initialize()
        return await fn(session, init)


@pytest.mark.asyncio
async def test_local_m7_tool_discovery_schema_and_read_write_audit_integrity(
    surreal_settings: Settings, admin_caller: CallerContext
) -> None:
    """Local G3-G6 equivalents: protocol init, 37-tool schema audit, reads, writes,
    frozen supersession, failed-write audit cleanliness, and API restart persistence.
    """
    svc = build_container(surreal_settings)
    try:
        proj = svc.projects.register(
            admin_caller, ProjectCreate(slug="m7-accept", name="M7 Acceptance Test")
        )
        other_proj = svc.projects.register(
            admin_caller, ProjectCreate(slug="m7-other", name="M7 Isolated Project")
        )
        svc.context.publish(
            admin_caller,
            ContextRecordCreate(
                project_id=proj.id,
                key="arch/storage",
                title="Local SurrealDB Authority",
                content="Persistent RocksDB-backed SurrealDB is the sole ECB database.",
            ),
        )
        dec = svc.decisions.create(
            admin_caller,
            DecisionCreate(
                project_id=proj.id,
                key="ADR-ACCEPT-1",
                title="Original Frozen Decision",
                rationale="Initial rationale must remain immutable once frozen.",
            ),
        )
        for rev, state in (
            (1, RecordState.PROPOSED),
            (2, RecordState.APPROVED),
            (3, RecordState.FROZEN),
        ):
            dec = svc.decisions.transition(
                admin_caller, dec.id, DecisionTransition(expected_revision=rev, target_state=state)
            )
        original_rationale = dec.rationale

        _, key_agent = svc.auth.issue_credential(
            admin_caller, client_id="m7-accept-agent", label="M7 Agent", is_admin=False
        )
        svc.auth.grant_membership(
            admin_caller, project_id=proj.id, client_id="m7-accept-agent", role=Role.AGENT
        )
        _, key_maintainer = svc.auth.issue_credential(
            admin_caller, client_id="m7-accept-maint", label="M7 Maintainer", is_admin=False
        )
        svc.auth.grant_membership(
            admin_caller, project_id=proj.id, client_id="m7-accept-maint", role=Role.MAINTAINER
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

            async def _run_reads_and_discovery(session: ClientSession, init: Any) -> str:
                # G3 local: negotiated protocol info
                assert init.serverInfo.name == "engineering-context-bridge"
                assert init.protocolVersion

                # G4 local: schema validity & zero secret/path leakage
                listed = await session.list_tools()
                names = [t.name for t in listed.tools]
                assert len(names) == 37
                assert "sync_trigger" not in names
                assert "decision_list" in names
                assert "shell_exec" not in names
                assert "sql_query" not in names
                for tool in listed.tools:
                    assert tool.description and len(tool.description.strip()) > 10
                    assert isinstance(tool.inputSchema, dict)
                    assert tool.inputSchema.get("type") == "object"
                    serialized = json.dumps(tool.model_dump(mode="json"))
                    for pat in _SECRET_LEAK_PATTERNS:
                        assert not pat.search(serialized), (
                            f"Tool '{tool.name}' leaked pattern {pat.pattern}"
                        )

                # G5 local: comprehensive read suite
                p_get = await session.call_tool("project_get", {"project_id": proj.id})
                assert not p_get.isError
                assert json.loads(p_get.content[0].text)["slug"] == "m7-accept"

                c_search = await session.call_tool(
                    "context_search", {"project_id": proj.id, "query": "RocksDB"}
                )
                assert not c_search.isError
                assert len(json.loads(c_search.content[0].text)["records"]) == 1

                c_hist = await session.call_tool(
                    "context_history", {"project_id": proj.id, "key_or_lineage": "arch/storage"}
                )
                assert not c_hist.isError
                assert len(json.loads(c_hist.content[0].text)["records"]) == 1

                d_list = await session.call_tool(
                    "decision_list", {"project_id": proj.id, "state": "FROZEN"}
                )
                assert not d_list.isError
                d_items = json.loads(d_list.content[0].text)["decisions"]
                assert len(d_items) == 1 and d_items[0]["id"] == dec.id

                d_get = await session.call_tool("decision_get", {"decision_id": dec.id})
                assert not d_get.isError
                assert json.loads(d_get.content[0].text)["rationale"] == original_rationale

                cf_list = await session.call_tool("conflict_list", {"project_id": proj.id})
                assert not cf_list.isError
                assert json.loads(cf_list.content[0].text)["conflicts"] == []

                # G6 local: authorized write & failed-write checks
                ho = await session.call_tool(
                    "handoff_create",
                    {
                        "project_id": proj.id,
                        "title": "M7 Local Acceptance Handoff",
                        "summary": "Verified over local Streamable HTTP /mcp",
                    },
                )
                assert not ho.isError
                ho_id = str(json.loads(ho.content[0].text)["id"])

                # Snapshot audit count before intentionally failing writes
                before_audits = svc.audit.query(admin_caller, project_id=proj.id, limit=200)

                # Invalid frozen-decision transition must fail
                bad_tr = await session.call_tool(
                    "decision_transition",
                    {"decision_id": dec.id, "expected_revision": 4, "target_state": "DRAFT"},
                )
                assert bad_tr.isError

                # Cross-project read/write must fail
                cross_r = await session.call_tool("project_get", {"project_id": other_proj.id})
                assert cross_r.isError
                cross_w = await session.call_tool(
                    "handoff_create",
                    {
                        "project_id": other_proj.id,
                        "title": "Denied",
                        "summary": "Cross-project write",
                    },
                )
                assert cross_w.isError

                # Verify failed writes created NO misleading success audit records
                after_fail_audits = svc.audit.query(admin_caller, project_id=proj.id, limit=200)
                assert len(after_fail_audits) == len(before_audits)
                other_audits = svc.audit.query(admin_caller, project_id=other_proj.id, limit=50)
                assert not any(a.actor_client_id == "m7-accept-agent" for a in other_audits)
                return ho_id

            ho_id = await _with_http_mcp(mcp_url, key_agent, _run_reads_and_discovery)

            # Explicit supersession by authorized MAINTAINER preserves frozen original
            async def _run_supersede(session: ClientSession, _init: Any) -> str:
                sup = await session.call_tool(
                    "decision_supersede",
                    {
                        "decision_id": dec.id,
                        "title": "Superseding Decision v2",
                        "rationale": "Updated rationale via explicit supersession.",
                        "new_state": "APPROVED",
                        "reason": "M7 acceptance verification",
                    },
                )
                assert not sup.isError
                new_dec = json.loads(sup.content[0].text)
                assert new_dec["supersedes_id"] == dec.id
                assert new_dec["revision"] == dec.revision + 1

                # Original decision content remains preserved and marked SUPERSEDED
                old_dec = json.loads(
                    (await session.call_tool("decision_get", {"decision_id": dec.id}))
                    .content[0]
                    .text
                )
                assert old_dec["state"] == "SUPERSEDED"
                assert old_dec["rationale"] == original_rationale
                assert old_dec["superseded_by_id"] == new_dec["id"]
                return str(new_dec["id"])

            new_dec_id = await _with_http_mcp(mcp_url, key_maintainer, _run_supersede)

        # Verify audit events carry actor, origin, project, operation, entity_id, timestamp
        audits = svc.audit.query(admin_caller, project_id=proj.id, limit=100)
        ho_audits = [a for a in audits if a.entity_id == ho_id]
        assert len(ho_audits) == 1
        assert ho_audits[0].actor_client_id == "m7-accept-agent"
        assert ho_audits[0].origin == "http"
        assert ho_audits[0].project_id == proj.id
        assert ho_audits[0].operation == OperationType.CREATE
        assert ho_audits[0].created_at is not None

        sup_audits = [a for a in audits if a.entity_id == new_dec_id]
        assert len(sup_audits) == 1
        assert sup_audits[0].actor_client_id == "m7-accept-maint"
        assert sup_audits[0].origin == "http"
        assert sup_audits[0].operation == OperationType.SUPERSEDE

        # Restart API and verify read persistence
        app_restart = create_app(
            cfg,
            container=svc,
            mount_mcp=True,
            allowed_hosts=["127.0.0.1", "localhost"],
        )
        with _run_uvicorn(app_restart, port) as base2:

            async def _verify_after_restart(session: ClientSession, _init: Any) -> None:
                got = await session.call_tool("handoff_get", {"handoff_id": ho_id})
                assert not got.isError
                assert json.loads(got.content[0].text)["title"] == "M7 Local Acceptance Handoff"
                got_d = await session.call_tool("decision_get", {"decision_id": new_dec_id})
                assert not got_d.isError
                assert json.loads(got_d.content[0].text)["supersedes_id"] == dec.id

            await _with_http_mcp(f"{base2}/mcp", key_agent, _verify_after_restart)
    finally:
        svc.close()


def test_local_m7_security_negative_controls_and_route_exposure(
    surreal_settings: Settings, admin_caller: CallerContext
) -> None:
    """G7 local negative tests: auth, revocation, RBAC, retired routes, 413, 429, redaction."""
    limited_settings = surreal_settings.model_copy(
        update={
            "auth_enabled": True,
            "rate_limit_per_minute": 10,
            "request_max_bytes": 1024,
        }
    )
    svc = build_container(limited_settings)
    try:
        p1 = svc.projects.register(admin_caller, ProjectCreate(slug="g7-p1", name="G7 One"))
        p2 = svc.projects.register(admin_caller, ProjectCreate(slug="g7-p2", name="G7 Two"))
        _, key_reader = svc.auth.issue_credential(
            admin_caller, client_id="g7-reader", label="G7 Reader", is_admin=False
        )
        svc.auth.grant_membership(
            admin_caller, project_id=p1.id, client_id="g7-reader", role=Role.READER
        )
        _, key_revoked = svc.auth.issue_credential(
            admin_caller, client_id="g7-revoked", label="G7 Revoked", is_admin=False
        )
        svc.auth.revoke_credential(admin_caller, "g7-revoked")

        app = create_app(
            limited_settings,
            container=svc,
            mount_mcp=True,
            allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        )
        with TestClient(app) as client:
            # 1. Missing, invalid, and revoked credentials rejected (401)
            assert client.post("/mcp", json={}).status_code == 401
            assert (
                client.post(
                    "/mcp",
                    headers={"Authorization": "Bearer ecb_key_invalid_token_999"},
                    json={},
                ).status_code
                == 401
            )
            r_rev = client.post(
                "/mcp",
                headers={"Authorization": f"Bearer {key_revoked}"},
                json={},
            )
            assert r_rev.status_code == 401
            assert key_revoked not in r_rev.text

            # 2. Reader denied write, admin backups, credential revocation, and cross-project
            h_reader = {"Authorization": f"Bearer {key_reader}"}
            assert client.get(f"/api/v1/projects/{p2.id}", headers=h_reader).status_code == 403
            assert client.get("/api/v1/backups", headers=h_reader).status_code == 403
            assert client.post("/api/v1/backups", headers=h_reader).status_code == 403
            assert (
                client.post("/api/v1/admin/credentials/g7-revoked/revoke", headers=h_reader)
                .status_code
                == 403
            )

            # 3. Retired cloud-sync endpoints are not exposed (404)
            assert client.post("/api/v1/sync/ingest", headers=h_reader, json={}).status_code == 404
            assert client.post("/api/v1/sync/trigger", headers=h_reader, json={}).status_code == 404

            # 4. Rate limit enforced (10/min configured -> 11th hits 429)
            _, key_rl = svc.auth.issue_credential(
                admin_caller, client_id="g7-rl", label="G7 Rate Limit", is_admin=False
            )
            svc.auth.grant_membership(
                admin_caller, project_id=p1.id, client_id="g7-rl", role=Role.READER
            )
            h_rl = {"Authorization": f"Bearer {key_rl}"}
            statuses = [client.get("/api/v1/projects", headers=h_rl).status_code for _ in range(11)]
            assert statuses[:10] == [200] * 10
            assert statuses[10] == 429

            # 5. Oversized payload rejected (413)
            oversized = json.dumps({"padding": "x" * 2048})
            r_big = client.post(
                f"/api/v1/projects/{p1.id}/handoffs",
                headers={**h_reader, "Content-Type": "application/json"},
                content=oversized,
            )
            assert r_big.status_code == 413

        # 6. Secret redaction in structured logs
        sample_key = "ecb_key_secret_test_value_123456"
        sample_openai = "sk-test_secret_token_value_123456789"
        redacted = redact_string(f"Bearer {sample_key} and {sample_openai}")
        assert sample_key not in redacted
        assert sample_openai not in redacted
        rv = redact_value({"api_key": sample_key, "nested": {"password": "pw", "ok": "visible"}})
        assert rv["api_key"] == "[REDACTED]"
        assert rv["nested"]["password"] == "[REDACTED]"
        assert rv["nested"]["ok"] == "visible"

        fmt = StructuredJsonFormatter()
        rec = logging.LogRecord(
            name="ecb.api",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg=f"Auth header Bearer {sample_key}",
            args=(),
            exc_info=None,
        )
        formatted = fmt.format(rec)
        assert sample_key not in formatted
    finally:
        svc.close()


@pytest.mark.asyncio
async def test_local_m7_stdio_works_without_tunnel_and_matches_http_state(
    surreal_settings: Settings,
    admin_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """G8 local test: real STDIO subprocess works with tunnel disabled/absent and shares state."""
    monkeypatch.delenv("CONTROL_PLANE_API_KEY", raising=False)
    monkeypatch.delenv("CONTROL_PLANE_TUNNEL_ID", raising=False)
    t_info = inspect_prerequisites(
        Settings(api_host="127.0.0.1", api_port=59998, tunnel_client_bin="missing-tunnel")
    )
    assert t_info["ready_to_start"] is False

    svc = build_container(surreal_settings)
    try:
        proj = svc.projects.register(
            admin_caller, ProjectCreate(slug="g8-parity", name="G8 Parity Project")
        )
        _, key_agent = svc.auth.issue_credential(
            admin_caller, client_id="g8-http-agent", label="G8 Agent", is_admin=False
        )
        svc.auth.grant_membership(
            admin_caller, project_id=proj.id, client_id="g8-http-agent", role=Role.AGENT
        )

        # Write via Streamable HTTP /mcp first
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

            async def _http_write(session: ClientSession, _init: Any) -> str:
                res = await session.call_tool(
                    "handoff_create",
                    {
                        "project_id": proj.id,
                        "title": "G8 Cross-Transport Handoff",
                        "summary": "Written via HTTP, read via STDIO with tunnel stopped.",
                    },
                )
                assert not res.isError
                return str(json.loads(res.content[0].text)["id"])

            http_ho_id = await _with_http_mcp(f"{base}/mcp", key_agent, _http_write)

        # HTTP server and tunnel are BOTH stopped now; launch real STDIO subprocess
        env = dict(os.environ)
        env["ECB_SURREALDB_USERNAME"] = surreal_settings.surrealdb_username
        env["ECB_SURREALDB_PASSWORD"] = surreal_settings.surrealdb_password
        env["ECB_LOCAL_CLIENT_ID"] = "antigravity-g8-stdio"
        env.pop("CONTROL_PLANE_API_KEY", None)
        env.pop("CONTROL_PLANE_TUNNEL_ID", None)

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
            assert len(tools.tools) == 37
            assert any(t.name == "decision_list" for t in tools.tools)
            assert not any(t.name == "sync_trigger" for t in tools.tools)

            got = await session.call_tool("handoff_get", {"handoff_id": http_ho_id})
            assert not got.isError
            ho_obj = json.loads(got.content[0].text)
            assert ho_obj["title"] == "G8 Cross-Transport Handoff"
            assert ho_obj["author_client_id"] == "g8-http-agent"

            # Write via STDIO too and confirm audit trail + DB visibility
            dec = await session.call_tool(
                "decision_create",
                {
                    "project_id": proj.id,
                    "key": "ADR-G8-STDIO",
                    "title": "STDIO Offline Decision",
                    "rationale": "Created with no HTTP server or tunnel running.",
                },
            )
            assert not dec.isError
            stdio_dec_id = str(json.loads(dec.content[0].text)["id"])

        reloaded = svc.decisions.get(admin_caller, stdio_dec_id)
        assert reloaded.origin == "stdio"
        assert reloaded.author_client_id == "antigravity-g8-stdio"
    finally:
        svc.close()
