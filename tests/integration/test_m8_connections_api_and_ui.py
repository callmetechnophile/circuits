"""Integration tests for ECB M8 Connections API, offline Copy-Paste UI, and live verifier."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from apps.api.app import create_app
from ecb.config import Settings
from ecb.domain.enums import Role
from ecb.domain.models import ProjectCreate
from ecb.m8.models import ConnectionProfileCreate
from ecb.security.context import CallerContext
from ecb.services.container import build_container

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


def test_m8_ui_auth_profile_lifecycle_rotation_and_revocation(
    surreal_settings: Settings, admin_caller: CallerContext
) -> None:
    svc = build_container(surreal_settings)
    try:
        p1 = svc.projects.register(admin_caller, ProjectCreate(slug="m8-alpha", name="M8 Alpha"))
        _, admin_key = svc.auth.issue_credential(
            admin_caller, client_id="m8-admin-ui", label="Admin", is_admin=True
        )
        _, reader_key = svc.auth.issue_credential(
            admin_caller, client_id="m8-nonadmin", label="Reader", is_admin=False
        )
        svc.auth.grant_membership(
            admin_caller, project_id=p1.id, client_id="m8-nonadmin", role=Role.READER
        )
        h_admin = {"Authorization": f"Bearer {admin_key}"}
        h_reader = {"Authorization": f"Bearer {reader_key}"}

        app = create_app(
            surreal_settings,
            container=svc,
            mount_mcp=True,
            allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        )
        with TestClient(app) as client:
            # 1. Offline Copy-Paste UI served with zero external CDN URLs
            ui = client.get("/connections")
            assert ui.status_code == 200
            assert "Universal MCP Connections" in ui.text
            assert "cdn." not in ui.text.lower()
            assert "fonts.googleapis.com" not in ui.text.lower()

            # 2. API requires auth; profile CRUD requires admin
            assert client.get("/api/v1/connections/platforms").status_code == 401
            assert client.get("/api/v1/connections/profiles", headers=h_reader).status_code == 403
            assert (
                client.post(
                    "/api/v1/connections/profiles",
                    headers=h_reader,
                    json={"platform_id": "generic-http", "label": "Denied", "project_ids": [p1.id]},
                ).status_code
                == 403
            )

            # 3. Matrix & preview endpoints
            mat = client.get("/api/v1/connections/matrix", headers=h_admin)
            assert mat.status_code == 200
            assert mat.json()["total_platforms"] >= 8
            assert mat.json()["status_counts"]["UNSUPPORTED"] == 1

            # 4. Unsupported platform & admin-role profile rejected
            bad_plat = client.post(
                "/api/v1/connections/profiles",
                headers=h_admin,
                json={"platform_id": "gemini-web", "label": "Nope", "project_ids": [p1.id]},
            )
            assert bad_plat.status_code == 400
            bad_role = client.post(
                "/api/v1/connections/profiles",
                headers=h_admin,
                json={
                    "platform_id": "generic-http",
                    "label": "No Admin",
                    "project_ids": [p1.id],
                    "role": "admin",
                },
            )
            assert bad_role.status_code == 403

            # 5. Create scoped profile -> returns key once; NOT persisted in GET profile
            created = client.post(
                "/api/v1/connections/profiles",
                headers=h_admin,
                json={
                    "platform_id": "generic-http",
                    "label": "M8 Integration Client",
                    "project_ids": [p1.id],
                    "role": "agent",
                },
            )
            assert created.status_code == 201
            c_body = created.json()
            prof_id = c_body["profile"]["id"]
            key_v1 = c_body["api_key_once"]
            assert key_v1.startswith("ecb_key_")

            fetched = client.get(f"/api/v1/connections/profiles/{prof_id}", headers=h_admin)
            assert fetched.status_code == 200
            assert key_v1 not in fetched.text

            # Key v1 works on /api/v1/projects
            assert (
                client.get("/api/v1/projects", headers={"Authorization": f"Bearer {key_v1}"})
                .status_code
                == 200
            )

            # 6. Rotate key -> new key works, old key immediately rejected (401)
            rot = client.post(
                f"/api/v1/connections/profiles/{prof_id}/rotate", headers=h_admin
            )
            assert rot.status_code == 200
            key_v2 = rot.json()["api_key_once"]
            assert key_v2 != key_v1
            assert rot.json()["profile"]["rotation_version"] == 2
            assert (
                client.get("/api/v1/projects", headers={"Authorization": f"Bearer {key_v1}"})
                .status_code
                == 401
            )
            assert (
                client.get("/api/v1/projects", headers={"Authorization": f"Bearer {key_v2}"})
                .status_code
                == 200
            )

            # 7. Revoke profile -> key v2 immediately rejected (401)
            rev = client.post(
                f"/api/v1/connections/profiles/{prof_id}/revoke", headers=h_admin
            )
            assert rev.status_code == 200
            assert rev.json()["is_revoked"] is True
            assert (
                client.get("/api/v1/projects", headers={"Authorization": f"Bearer {key_v2}"})
                .status_code
                == 401
            )
    finally:
        svc.close()


@pytest.mark.asyncio
async def test_m8_automated_read_only_verifier_upgrades_status_only_on_live_pass(
    surreal_settings: Settings, admin_caller: CallerContext
) -> None:
    svc = build_container(surreal_settings)
    try:
        p1 = svc.projects.register(admin_caller, ProjectCreate(slug="m8-ver-1", name="M8 Ver 1"))
        svc.projects.register(admin_caller, ProjectCreate(slug="m8-ver-2", name="M8 Ver 2"))

        prof, raw_key, _ = svc.connections.create_profile(
            admin_caller,
            payload=ConnectionProfileCreate(
                platform_id="generic-http",
                label="M8 Live Verify",
                project_ids=[p1.id],
                role=Role.READER,
            ),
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
            res = await svc.connections.verify_connection(
                admin_caller,
                prof.id,
                target_url=f"{base}/mcp",
                probe_api_key=raw_key,
            )
            assert res.overall_ok is True
            assert res.status.value == "FUNCTIONALLY_VERIFIED"
            assert res.tool_count == 37
            assert res.server_name == "engineering-context-bridge"
            check_map = {c.check: c.passed for c in res.checks}
            assert check_map["reachability"] is True
            assert check_map["auth_enforced"] is True
            assert check_map["mcp_initialize"] is True
            assert check_map["tool_discovery"] is True
            assert check_map["project_isolation"] is True

            # Persisted on profile
            reloaded = svc.connections.get_profile(admin_caller, prof.id)
            assert reloaded.status.value == "FUNCTIONALLY_VERIFIED"
            assert reloaded.last_health_ok is True
            assert reloaded.last_connected_at is not None
    finally:
        svc.close()
