"""Integration tests for M3 global Antigravity config merge & multi-workspace isolation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from apps.mcp.server import create_mcp_server
from ecb.config import Settings
from ecb.domain.enums import Role
from ecb.domain.exceptions import AuthorizationError, NotFoundError
from ecb.domain.models import ProjectCreate, WorkspaceCreate
from ecb.integration.antigravity_config import (
    ConfigMergeError,
    build_http_entry,
    build_stdio_entry,
    merge_mcp_config,
)
from ecb.security.context import CallerContext
from ecb.services.container import build_container
from ecb.services.workspace_service import normalize_repo_identity


def test_repo_identity_normalization() -> None:
    https = normalize_repo_identity("https://github.com/callmetechnophile/circuits.git")
    ssh = normalize_repo_identity("git@github.com:CallMeTechnophile/CIRCUITS.git")
    assert https == "github.com/callmetechnophile/circuits"
    assert ssh == https


def test_antigravity_config_merge_is_non_destructive(tmp_path: Path) -> None:
    cfg_path = tmp_path / "mcp_config.json"
    original = {
        "mcpServers": {
            "existing-server": {
                "command": "node",
                "args": ["server.js"],
            }
        }
    }
    cfg_path.write_text(json.dumps(original, indent=2), encoding="utf-8")

    entry = build_stdio_entry(database_url="sqlite:///D:/test/ecb.db", python_executable="python")

    # Dry run does not modify file or create backup
    preview = merge_mcp_config(cfg_path, "ecb", entry, apply=False)
    assert preview["applied"] is False
    assert preview["backup_path"] is None
    assert "ecb" not in json.loads(cfg_path.read_text(encoding="utf-8"))["mcpServers"]

    # Apply creates backup and preserves existing server
    applied = merge_mcp_config(cfg_path, "ecb", entry, apply=True)
    assert applied["applied"] is True
    assert applied["backup_path"] is not None
    backup_file = Path(applied["backup_path"])
    assert backup_file.exists()
    assert json.loads(backup_file.read_text(encoding="utf-8")) == original

    updated = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert "existing-server" in updated["mcpServers"]
    assert "ecb" in updated["mcpServers"]
    assert updated["mcpServers"]["ecb"]["command"] == "python"
    assert updated["mcpServers"]["ecb"]["env"]["PYTHONPATH"].endswith("mcp-connector")

    # Duplicate entry refuses silent overwrite
    with pytest.raises(ConfigMergeError):
        merge_mcp_config(
            cfg_path, "ecb", build_http_entry(server_url="https://example.com/mcp"), apply=True
        )

    # Corrupt JSON refuses overwrite
    bad_path = tmp_path / "corrupt.json"
    bad_path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ConfigMergeError):
        merge_mcp_config(bad_path, "ecb", entry, apply=True)
    assert bad_path.read_text(encoding="utf-8") == "{not valid json"


@pytest.mark.asyncio
async def test_two_workspaces_isolated_read_write_and_restart(
    sqlite_url: str, admin_caller: CallerContext, tmp_path: Path
) -> None:
    ws_a_path = tmp_path / "workspace-circuits"
    ws_b_path = tmp_path / "workspace-radar"
    ws_a_path.mkdir()
    ws_b_path.mkdir()

    container = build_container(Settings(database_url=sqlite_url, node_mode="local"))
    try:
        mcp_server = create_mcp_server(
            container,
            default_caller_factory=lambda: admin_caller,
            allowed_hosts=["127.0.0.1", "localhost"],
        )
        async with create_connected_server_and_client_session(mcp_server) as session:
            pa = json.loads(
                (
                    await session.call_tool(
                        "project_register", {"slug": "circuits", "name": "CIRCUITS"}
                    )
                )
                .content[0]
                .text
            )
            pb = json.loads(
                (await session.call_tool("project_register", {"slug": "radar", "name": "RADAR"}))
                .content[0]
                .text
            )

            await session.call_tool(
                "workspace_register",
                {
                    "project_id": pa["id"],
                    "name": "circuits-local",
                    "local_path": str(ws_a_path),
                    "repo_identity": "https://github.com/callmetechnophile/circuits.git",
                },
            )
            await session.call_tool(
                "workspace_register",
                {
                    "project_id": pb["id"],
                    "name": "radar-local",
                    "local_path": str(ws_b_path),
                    "repo_identity": "git@github.com:callmetechnophile/radar.git",
                },
            )

            # Resolve independently via path and via SSH/HTTPS normalized repo URL
            res_a = json.loads(
                (
                    await session.call_tool(
                        "workspace_resolve",
                        {"repo_identity": "git@github.com:callmetechnophile/circuits.git"},
                    )
                )
                .content[0]
                .text
            )
            assert res_a["project"]["id"] == pa["id"]

            res_b = json.loads(
                (await session.call_tool("workspace_resolve", {"local_path": str(ws_b_path)}))
                .content[0]
                .text
            )
            assert res_b["project"]["id"] == pb["id"]

            # Unknown workspace returns explicit error
            miss = await session.call_tool(
                "workspace_resolve", {"local_path": str(tmp_path / "unregistered")}
            )
            assert miss.isError

            # Write isolated context into each project
            await session.call_tool(
                "context_publish",
                {
                    "project_id": pa["id"],
                    "key": "status",
                    "title": "CIRCUITS Status",
                    "content": "UniqueTokenCircuitsAlpha",
                },
            )
            await session.call_tool(
                "context_publish",
                {
                    "project_id": pb["id"],
                    "key": "status",
                    "title": "RADAR Status",
                    "content": "UniqueTokenRadarBeta",
                },
            )

            hits_a = json.loads(
                (
                    await session.call_tool(
                        "context_search", {"project_id": pa["id"], "query": "UniqueTokenRadarBeta"}
                    )
                )
                .content[0]
                .text
            )
            assert hits_a["records"] == []
            hits_b = json.loads(
                (
                    await session.call_tool(
                        "context_search", {"project_id": pb["id"], "query": "UniqueTokenRadarBeta"}
                    )
                )
                .content[0]
                .text
            )
            assert len(hits_b["records"]) == 1
    finally:
        container.close()

    # Restart simulation: reopen fresh container and verify persistence + scoped client access
    container2 = build_container(Settings(database_url=sqlite_url, node_mode="local"))
    try:
        ws_a, proj_a = container2.workspaces.resolve(admin_caller, local_path=str(ws_a_path))
        assert ws_a.name == "circuits-local"
        assert proj_a.slug == "circuits"

        scoped_b = CallerContext(
            client_id="agent-radar-only",
            origin="test",
            roles=frozenset({Role.AGENT}),
            allowed_project_ids=frozenset({pb["id"]}),
        )
        with pytest.raises(AuthorizationError):
            container2.workspaces.resolve(scoped_b, local_path=str(ws_a_path))
        with pytest.raises(NotFoundError):
            container2.workspaces.resolve(scoped_b, local_path=str(tmp_path / "missing"))
    finally:
        container2.close()


def test_credential_failure_behavior_for_stdio_key(sqlite_url: str) -> None:
    container = build_container(Settings(database_url=sqlite_url, node_mode="local"))
    try:
        from ecb.domain.exceptions import AuthenticationError

        with pytest.raises(AuthenticationError):
            container.auth.authenticate_api_key("ecb_key_nonexistent_12345")
    finally:
        container.close()


def test_workspace_duplicate_project_conflict(sqlite_url: str, admin_caller: CallerContext) -> None:
    from ecb.domain.exceptions import ConflictError

    container = build_container(Settings(database_url=sqlite_url, node_mode="local"))
    try:
        p1 = container.projects.register(admin_caller, ProjectCreate(slug="p1", name="P1"))
        p2 = container.projects.register(admin_caller, ProjectCreate(slug="p2", name="P2"))
        container.workspaces.register(
            admin_caller,
            WorkspaceCreate(project_id=p1.id, name="w1", local_path="D:/shared/path"),
        )
        with pytest.raises(ConflictError):
            container.workspaces.register(
                admin_caller,
                WorkspaceCreate(project_id=p2.id, name="w2", local_path="D:/shared/path"),
            )
    finally:
        container.close()
