#!/usr/bin/env python3
"""Validate CIRCUIT plugin & marketplace manifests and build a reproducible release ZIP."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

_FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?$")
_SECRET_RE = re.compile(
    r"(sk-proj-|sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|"
    r"ecb_key_[A-Za-z0-9_-]{8,}|BEGIN [A-Z ]*PRIVATE KEY)"
)


def _read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object.")
    return data


def _check_skill_frontmatter(skill_path: Path) -> None:
    text = skill_path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"{skill_path} missing YAML frontmatter start.")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError(f"{skill_path} has malformed YAML frontmatter.")
    fm = parts[1]
    if "name:" not in fm or "description:" not in fm:
        raise ValueError(f"{skill_path} frontmatter must define name and description.")


def _validate_optional_mcp_json(mcp_json_path: Path) -> None:
    """If mcp.json is present, require a real public HTTPS Streamable HTTP URL (no placeholders)."""
    if not mcp_json_path.is_file():
        return
    mj = _read_json(mcp_json_path)
    servers = mj.get("mcpServers")
    if not isinstance(servers, dict) or "circuit" not in servers:
        raise ValueError("plugin/mcp.json must declare mcpServers.circuit.")
    srv = servers["circuit"]
    if srv.get("transport") != "streamable-http":
        raise ValueError("plugin/mcp.json must use streamable-http for remote agents.")
    if "command" in srv:
        raise ValueError("plugin/mcp.json must not declare local stdio command.")
    raw_url = str(srv.get("url", "")).strip()
    if "${" in raw_url or "<" in raw_url:
        raise ValueError("plugin/mcp.json must not contain placeholder URLs.")
    parsed = urlparse(raw_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("plugin/mcp.json url must be a real absolute https:// URL.")
    if parsed.hostname in ("localhost", "127.0.0.1", "0.0.0.0"):
        raise ValueError("plugin/mcp.json must not point to localhost.")


def validate_distribution(repo_root: Path) -> dict[str, Any]:
    """Validate marketplace.json, plugin.json, SKILL.md, optional mcp.json, and secret hygiene."""
    marketplace_path = repo_root / ".agents" / "plugins" / "marketplace.json"
    plugin_dir = repo_root / "plugin"
    plugin_json_path = plugin_dir / "plugin.json"
    mcp_json_path = plugin_dir / "mcp.json"
    skill_path = plugin_dir / "skills" / "circuit" / "SKILL.md"

    for p in (marketplace_path, plugin_json_path, skill_path):
        if not p.is_file():
            raise FileNotFoundError(f"Required plugin distribution file missing: {p}")

    mp = _read_json(marketplace_path)
    plugins = mp.get("plugins")
    if not isinstance(plugins, list) or not plugins:
        raise ValueError("marketplace.json must declare at least one plugin.")
    first = plugins[0]
    if first.get("name") != "circuit" or not (repo_root / str(first.get("source", ""))).is_dir():
        raise ValueError("marketplace.json circuit entry is invalid.")

    pj = _read_json(plugin_json_path)
    for req in ("name", "version", "description", "license"):
        if not pj.get(req):
            raise ValueError(f"plugin.json missing required field '{req}'.")
    version = str(pj["version"])
    if not _SEMVER_RE.match(version):
        raise ValueError(f"plugin.json version '{version}' is not valid semver.")

    # Ensure plugin.json never dangles to a missing mcp.json
    if pj.get("mcp") and not mcp_json_path.is_file():
        raise ValueError("plugin.json references mcp file that does not exist.")

    _validate_optional_mcp_json(mcp_json_path)
    _check_skill_frontmatter(skill_path)

    # Scan every file in plugin/ and marketplace.json for embedded secrets
    for f in [marketplace_path, *sorted(p for p in plugin_dir.rglob("*") if p.is_file())]:
        txt = f.read_text(encoding="utf-8")
        if _SECRET_RE.search(txt):
            raise ValueError(f"Potential secret detected in distributable file: {f}")

    return {
        "name": str(pj["name"]),
        "version": version,
        "plugin_dir": plugin_dir,
        "has_remote_mcp": mcp_json_path.is_file(),
    }


def build_reproducible_zip(plugin_dir: Path, out_zip: Path) -> str:
    """Create a deterministic ZIP (sorted entries, fixed timestamps) and return SHA-256."""
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in plugin_dir.rglob("*") if p.is_file())
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in files:
            rel = path.relative_to(plugin_dir).as_posix()
            info = zipfile.ZipInfo(filename=rel, date_time=_FIXED_ZIP_TIME)
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())
    return hashlib.sha256(out_zip.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate & package CIRCUIT Agent Plugin ZIP.")
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--out-dir", default="dist")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve()
    meta = validate_distribution(repo_root)
    if args.validate_only:
        print(
            json.dumps(
                {
                    "valid": True,
                    "name": meta["name"],
                    "version": meta["version"],
                    "has_remote_mcp": meta["has_remote_mcp"],
                }
            )
        )
        return 0

    out_dir = Path(args.out_dir).resolve()
    zip_name = f"circuit-plugin-v{meta['version']}.zip"
    zip_path = out_dir / zip_name
    digest = build_reproducible_zip(meta["plugin_dir"], zip_path)
    sums_path = out_dir / "SHA256SUMS.txt"
    sums_path.write_text(f"{digest}  {zip_name}\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "valid": True,
                "version": meta["version"],
                "has_remote_mcp": meta["has_remote_mcp"],
                "zip": str(zip_path),
                "sha256": digest,
                "checksums": str(sums_path),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
