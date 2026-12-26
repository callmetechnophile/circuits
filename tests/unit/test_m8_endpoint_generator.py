"""Unit tests for ECB M8 platform registry and deterministic endpoint generator."""

from __future__ import annotations

import json

import pytest

from ecb.config import Settings
from ecb.m8 import (
    CompatibilityStatus,
    ConnectionMode,
    generate_platform_artifact,
    get_platform_spec,
    list_platform_specs,
)


def test_registry_covers_all_required_platforms_and_separates_gemini_surfaces() -> None:
    specs = list_platform_specs()
    ids = {s.id for s in specs}
    assert {
        "chatgpt-web",
        "claude-web",
        "gemini-web",
        "gemini-enterprise",
        "perplexity-web",
        "meta-muse",
        "generic-http",
        "antigravity-stdio",
    }.issubset(ids)

    # Consumer Gemini Web must stay distinct and UNSUPPORTED
    assert get_platform_spec("gemini-web").mcp_supported is False
    assert get_platform_spec("gemini-web").baseline_status == CompatibilityStatus.UNSUPPORTED
    assert get_platform_spec("gemini-enterprise").mcp_supported is True
    assert get_platform_spec("gemini-enterprise").supported_transports == ["Streamable HTTP"]


def test_unprovisioned_remote_platforms_never_invent_urls_or_mark_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CONTROL_PLANE_TUNNEL_ID", raising=False)
    cfg = Settings(public_mcp_base_url="", tunnel_id="")
    for pid in ("claude-web", "gemini-enterprise", "perplexity-web", "meta-muse"):
        art = generate_platform_artifact(get_platform_spec(pid), cfg)
        assert art.ready is False
        assert art.endpoint_url is None
        assert art.readiness_status == CompatibilityStatus.CONFIGURATION_GENERATED
        assert art.blockers
        parsed = json.loads(art.config_text)
        assert isinstance(parsed, dict)
        assert "ecb_key_" not in art.config_text


def test_provisioned_https_platforms_generate_valid_configs_without_url_secrets() -> None:
    cfg = Settings(public_mcp_base_url="https://mcp-real.example.org")
    claude = generate_platform_artifact(
        get_platform_spec("claude-web"), cfg, profile_label="ECB Claude"
    )
    assert claude.endpoint_url == "https://mcp-real.example.org/mcp"
    assert claude.readiness_status == CompatibilityStatus.ENDPOINT_PROVISIONED
    assert claude.ready is False  # Not yet verified!
    assert "https://claude.ai/api/mcp/auth_callback" in json.dumps(claude.oauth_details)
    assert "Bearer" not in str(claude.endpoint_url)

    pplx = generate_platform_artifact(
        get_platform_spec("perplexity-web"), cfg, profile_label="ECB Perplexity"
    )
    assert pplx.cli_command is not None
    assert "perplexity computer connectors create" in pplx.cli_command
    assert pplx.endpoint_url == "https://mcp-real.example.org/mcp"

    muse = generate_platform_artifact(get_platform_spec("meta-muse"), cfg)
    assert muse.config_payload is not None
    assert muse.config_payload["mcpServers"]["ecb"]["transport"] == "streamable-http"


def test_chatgpt_tunnel_artifact_reflects_real_state_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CONTROL_PLANE_TUNNEL_ID", raising=False)
    blocked = generate_platform_artifact(
        get_platform_spec("chatgpt-web"), Settings(tunnel_id="")
    )
    assert blocked.readiness_status == CompatibilityStatus.BLOCKED
    assert blocked.ready is False

    prov = generate_platform_artifact(
        get_platform_spec("chatgpt-web"),
        Settings(tunnel_id="tunnel_test_placeholder_0123"),
        tunnel_ready_live=False,
    )
    assert prov.connection_mode == ConnectionMode.TUNNEL
    assert prov.endpoint_url == "https://api.openai.com/v1/tunnel/tunnel_test_placeholder_0123"
    assert prov.readiness_status == CompatibilityStatus.ENDPOINT_PROVISIONED
    assert prov.ready is False
    assert prov.blockers

    live = generate_platform_artifact(
        get_platform_spec("chatgpt-web"),
        Settings(tunnel_id="tunnel_test_placeholder_0123"),
        tunnel_ready_live=True,
    )
    assert live.ready is True
    assert live.cli_command is not None and "--mcp.oauth-discovery disabled" in live.cli_command


def test_antigravity_stdio_and_generic_http_artifacts() -> None:
    cfg = Settings(api_host="127.0.0.1", api_port=8000, mcp_path="/mcp")
    stdio_art = generate_platform_artifact(get_platform_spec("antigravity-stdio"), cfg)
    assert stdio_art.connection_mode == ConnectionMode.STDIO
    assert stdio_art.config_payload is not None
    assert "ecb" in stdio_art.config_payload["mcpServers"]
    assert "ECB_SURREALDB_PASSWORD" not in stdio_art.config_text

    http_art = generate_platform_artifact(get_platform_spec("generic-http"), cfg)
    assert http_art.endpoint_url == "http://127.0.0.1:8000/mcp"
    assert http_art.cli_command is not None and "curl" in http_art.cli_command
    assert "ecb_key_" not in http_art.config_text
