"""Helper CLI for OpenAI Secure MCP Tunnel (`openai/tunnel-client`) lifecycle & diagnostics.

Follows strictly the official `openai/tunnel-client` CLI flags and environment variables:
- `CONTROL_PLANE_API_KEY` (secret — kept outside Git)
- `CONTROL_PLANE_TUNNEL_ID` (from OpenAI Platform -> Settings -> Organization -> Tunnels)
- `tunnel-client run --control-plane.tunnel-id <ID> --mcp.server-url <URL>`
- `tunnel-client doctor`

Never invents undocumented flags, never fabricates connectivity, and never prints secrets.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from typing import Any

import httpx

from ecb.config import Settings


def _local_mcp_endpoint(settings: Settings) -> str:
    host = settings.api_host if settings.api_host != "0.0.0.0" else "127.0.0.1"
    return f"http://{host}:{settings.api_port}{settings.normalized_mcp_path}"


def _check_local_ready(settings: Settings) -> dict[str, Any]:
    host = settings.api_host if settings.api_host != "0.0.0.0" else "127.0.0.1"
    url = f"http://{host}:{settings.api_port}/ready"
    try:
        resp = httpx.get(url, timeout=3.0)
        return {"url": url, "status_code": resp.status_code, "ok": resp.status_code == 200}
    except Exception as exc:
        return {"url": url, "status_code": None, "ok": False, "error": type(exc).__name__}


def inspect_prerequisites(settings: Settings) -> dict[str, Any]:
    """Check binary, required env vars (booleans only — never values), and local /ready."""
    bin_path = shutil.which(settings.tunnel_client_bin)
    tunnel_id = os.environ.get("CONTROL_PLANE_TUNNEL_ID") or settings.tunnel_id
    has_api_key = bool(os.environ.get("CONTROL_PLANE_API_KEY", "").strip())
    local_ready = _check_local_ready(settings)
    mcp_url = _local_mcp_endpoint(settings)
    blockers: list[str] = []
    if not bin_path:
        blockers.append(
            f"Official OpenAI tunnel binary '{settings.tunnel_client_bin}' not found on PATH."
        )
    if not tunnel_id:
        blockers.append("CONTROL_PLANE_TUNNEL_ID (or ECB_TUNNEL_ID) is not set.")
    if not has_api_key:
        blockers.append("CONTROL_PLANE_API_KEY is not set.")
    if not local_ready["ok"]:
        blockers.append(f"Local ECB API not ready at {local_ready['url']}.")
    return {
        "ready_to_start": not blockers,
        "tunnel_client_binary": bin_path,
        "has_control_plane_tunnel_id": bool(tunnel_id),
        "has_control_plane_api_key": has_api_key,
        "local_mcp_url": mcp_url,
        "local_ready": local_ready,
        "official_command": (
            f"{settings.tunnel_client_bin} run "
            f"--control-plane.tunnel-id <CONTROL_PLANE_TUNNEL_ID> "
            f"--mcp.server-url {mcp_url}"
        ),
        "blockers": blockers,
    }


def run_with_reconnect(settings: Settings, *, max_restarts: int = 5, backoff_s: float = 2.0) -> int:
    """Launch official `tunnel-client run` with bounded reconnect backoff."""
    status = inspect_prerequisites(settings)
    if not status["ready_to_start"]:
        print(json.dumps(status, indent=2))
        return 2

    bin_path = str(status["tunnel_client_binary"])
    tunnel_id = os.environ.get("CONTROL_PLANE_TUNNEL_ID") or settings.tunnel_id
    mcp_url = _local_mcp_endpoint(settings)
    cmd = [
        bin_path,
        "run",
        "--control-plane.tunnel-id",
        tunnel_id,
        "--mcp.server-url",
        mcp_url,
    ]
    attempts = 0
    while attempts <= max_restarts:
        attempts += 1
        proc = subprocess.run(cmd, check=False)
        if proc.returncode == 0:
            return 0
        if attempts > max_restarts:
            return proc.returncode
        sleep_s = min(backoff_s * (2 ** (attempts - 1)), 60.0)
        time.sleep(sleep_s)
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check, diagnose, or run OpenAI Secure MCP Tunnel for local ECB."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="Check prerequisites, env vars, and local /ready status.")
    sub.add_parser("doctor", help="Run official `tunnel-client doctor`.")
    p_run = sub.add_parser("run", help="Run official `tunnel-client` with bounded reconnect.")
    p_run.add_argument("--max-restarts", type=int, default=5)
    p_run.add_argument("--backoff-s", type=float, default=2.0)
    args = parser.parse_args()

    settings = Settings()
    if args.command == "check":
        info = inspect_prerequisites(settings)
        print(json.dumps(info, indent=2))
        raise SystemExit(0 if info["ready_to_start"] else 2)
    if args.command == "doctor":
        bin_path = shutil.which(settings.tunnel_client_bin)
        if not bin_path:
            print(json.dumps(inspect_prerequisites(settings), indent=2))
            raise SystemExit(2)
        raise SystemExit(subprocess.run([bin_path, "doctor"], check=False).returncode)
    if args.command == "run":
        raise SystemExit(
            run_with_reconnect(settings, max_restarts=args.max_restarts, backoff_s=args.backoff_s)
        )


if __name__ == "__main__":
    main()
