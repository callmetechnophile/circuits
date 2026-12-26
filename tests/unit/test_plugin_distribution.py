"""Unit tests for CIRCUIT plugin manifests, reproducible packaging, and local installer."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from install.install import apply_action, detect_installed_clients
from scripts.package_plugin import build_reproducible_zip, validate_distribution

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_plugin_and_marketplace_manifests_valid_and_secret_free() -> None:
    meta = validate_distribution(REPO_ROOT)
    assert meta["name"] == "circuit"
    assert meta["version"] == "0.1.0"
    assert meta["has_remote_mcp"] is False

    # Verify marketplace source matches plugin/ and omits dangling mcp ref
    mp = json.loads((REPO_ROOT / ".agents" / "plugins" / "marketplace.json").read_text("utf-8"))
    assert mp["plugins"][0]["source"] == "plugin"
    assert "mcp" not in mp["plugins"][0]

    # Verify plugin.json matches exact CIRCUIT description and has no dangling/invented fields
    pj = json.loads((REPO_ROOT / "plugin" / "plugin.json").read_text("utf-8"))
    assert pj["name"] == "circuit"
    assert "Connect web AI agents to local IDEs" in pj["description"]
    assert isinstance(pj["author"], dict) and pj["author"]["name"] == "callmetechnophile"
    assert "icon" not in pj  # Agent Plugins discovers assets/icon.png structurally
    assert "mcp" not in pj
    assert not (REPO_ROOT / "plugin" / "mcp.json").exists()
    assert meta["logo"]["width"] == 256
    assert meta["logo"]["height"] == 256
    assert meta["logo"]["has_transparency"] is True
    assert meta["logo"]["bytes"] < 10_240
    assert mp["plugins"][0]["display_name"] == "CIRCUIT"
    assert mp["plugins"][0]["icon"] == "plugin/assets/icon.png"


def test_reproducible_plugin_zip_is_byte_for_byte_deterministic(tmp_path: Path) -> None:
    plugin_dir = REPO_ROOT / "plugin"
    zip_a = tmp_path / "a.zip"
    zip_b = tmp_path / "b.zip"
    hash_a = build_reproducible_zip(plugin_dir, zip_a)
    hash_b = build_reproducible_zip(plugin_dir, zip_b)
    assert hash_a == hash_b
    with zipfile.ZipFile(zip_a) as zf:
        names = set(zf.namelist())
        assert "plugin.json" in names
        assert "assets/icon.png" in names
        assert "assets/circuit-logo.png" in names
        assert "assets/circuit-concept.png" in names
        assert "skills/circuit/SKILL.md" in names
        assert "mcp.json" not in names


def test_installer_preserves_existing_servers_backs_up_and_uninstalls(tmp_path: Path) -> None:
    home = tmp_path / "home"
    proj = tmp_path / "proj"
    ag_cfg = home / ".gemini" / "antigravity" / "mcp_config.json"
    ag_cfg.parent.mkdir(parents=True)
    ag_cfg.write_text(
        json.dumps({"mcpServers": {"other-server": {"command": "echo", "args": ["ok"]}}}),
        encoding="utf-8",
    )
    (home / ".cursor").mkdir(parents=True)
    (proj / ".vscode").mkdir(parents=True)

    detected = detect_installed_clients(home, proj)
    assert "antigravity" in detected
    assert "cursor" in detected
    assert "vscode" in detected

    # Install across antigravity, cursor, claude-code, vscode
    install_res = apply_action(
        "install",
        ["antigravity", "cursor", "claude-code", "vscode"],
        home=home,
        project_dir=proj,
        repo_root=REPO_ROOT,
        python_exe="/usr/bin/python3",
        surreal_url="ws://127.0.0.1:8010/rpc",
        dry_run=False,
    )
    assert all(r["ok"] for r in install_res)

    # Antigravity preserved unrelated server and created backup
    ag_data = json.loads(ag_cfg.read_text("utf-8"))
    assert "other-server" in ag_data["mcpServers"]
    assert "circuit" in ag_data["mcpServers"]
    assert "cwd" in ag_data["mcpServers"]["circuit"]
    assert list(ag_cfg.parent.glob("mcp_config.json.circuit-*.bak"))

    # VS Code uses native "servers" root key with type "stdio"
    vs_data = json.loads((proj / ".vscode" / "mcp.json").read_text("utf-8"))
    assert vs_data["servers"]["circuit"]["type"] == "stdio"

    # Claude Code uses ".mcp.json" with type "stdio"
    cc_data = json.loads((proj / ".mcp.json").read_text("utf-8"))
    assert cc_data["mcpServers"]["circuit"]["type"] == "stdio"

    # Cursor uses "~/.cursor/mcp.json"
    cur_data = json.loads((home / ".cursor" / "mcp.json").read_text("utf-8"))
    assert "circuit" in cur_data["mcpServers"]

    # Uninstall removes circuit but preserves other-server
    apply_action(
        "uninstall",
        ["antigravity", "cursor", "claude-code", "vscode"],
        home=home,
        project_dir=proj,
        repo_root=REPO_ROOT,
        python_exe="/usr/bin/python3",
        surreal_url="ws://127.0.0.1:8010/rpc",
        dry_run=False,
    )
    ag_after = json.loads(ag_cfg.read_text("utf-8"))
    assert "other-server" in ag_after["mcpServers"]
    assert "circuit" not in ag_after["mcpServers"]
