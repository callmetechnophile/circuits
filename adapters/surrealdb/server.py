"""Local persistent SurrealDB server lifecycle and export/import manager.

Supports either a native `surreal` binary on PATH or rootless WSL Podman using
`docker.io/surrealdb/surrealdb:v2` backed by a persistent RocksDB volume bound
strictly to loopback (`127.0.0.1`). Zero external network exposure by default.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from adapters.surrealdb.client import SurrealConfig, SurrealDatabase


def _extract_host_port(url: str) -> tuple[str, int]:
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme in ("wss", "https") else 8000)
    return host, port


@dataclass(frozen=True, slots=True)
class LocalSurrealServerSpec:
    """Configuration for managing a dedicated local persistent SurrealDB instance."""

    url: str = "ws://127.0.0.1:8010/rpc"
    namespace: str = "ecb"
    database: str = "ecb"
    username: str = "ecb_local"
    password: str = ""
    container_name: str = "ecb-surreal-local"
    volume_name: str = "ecb-surreal-local-vol"
    image: str = "docker.io/surrealdb/surrealdb:v2"
    data_dir: str = ".ecb/surreal_data"
    wsl_distro: str = "Debian"

    def to_client_config(self) -> SurrealConfig:
        return SurrealConfig(
            url=self.url,
            namespace=self.namespace,
            database=self.database,
            username=self.username,
            password=self.password,
        )


class LocalSurrealManager:
    """Start, stop, health-check, export, and import a local persistent SurrealDB node."""

    def __init__(self, spec: LocalSurrealServerSpec) -> None:
        self.spec = spec
        host, port = _extract_host_port(spec.url)
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError(f"Local SurrealDB must bind to loopback only (got host '{host}').")
        self.host = host
        self.port = port
        self._native_bin = shutil.which("surreal")
        self._native_proc: subprocess.Popen[bytes] | None = None

    @property
    def mode(self) -> str:
        return "native" if self._native_bin else "wsl-podman"

    @property
    def http_endpoint(self) -> str:
        return f"http://{self.host}:{self.port}"

    def is_reachable(self) -> bool:
        db = SurrealDatabase(self.spec.to_client_config())
        try:
            return db.health_check()
        finally:
            db.close()

    def _run_wsl(self, shell_cmd: str, *, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["wsl", "-d", self.spec.wsl_distro, "-e", "sh", "-c", shell_cmd],
            capture_output=True,
            text=True,
            check=check,
        )

    def ensure_volume(self) -> None:
        if self._native_bin:
            Path(self.spec.data_dir).mkdir(parents=True, exist_ok=True)
            return
        vol = self.spec.volume_name
        self._run_wsl(
            f"podman --cgroup-manager=cgroupfs volume exists {vol} || "
            f"podman --cgroup-manager=cgroupfs volume create {vol}; "
            f"podman --cgroup-manager=cgroupfs run --rm --user 0 -v {vol}:/data "
            f"--entrypoint /bin/sh docker.io/library/postgres:16-alpine "
            f"-c 'chown 65532:65532 /data && chmod 0777 /data'"
        )

    def start(self, *, wait_timeout_s: float = 20.0) -> None:
        """Start the local persistent RocksDB SurrealDB server if not already reachable."""
        if not self.spec.password:
            raise ValueError("ECB_SURREALDB_PASSWORD must be configured for local SurrealDB.")
        if self.is_reachable():
            return
        self.ensure_volume()
        if self._native_bin:
            db_path = Path(self.spec.data_dir).resolve() / "ecb.db"
            cmd = [
                self._native_bin,
                "start",
                "--user",
                self.spec.username,
                "--pass",
                self.spec.password,
                "--bind",
                f"{self.host}:{self.port}",
                f"rocksdb://{db_path.as_posix()}",
            ]
            self._native_proc = subprocess.Popen(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        else:
            name = self.spec.container_name
            vol = self.spec.volume_name
            self._run_wsl(
                f"podman --cgroup-manager=cgroupfs rm -f {name} 2>/dev/null || true; "
                f"podman --cgroup-manager=cgroupfs run -d --rm --name {name} "
                f"-v {vol}:/data -p 127.0.0.1:{self.port}:8000 "
                f"{self.spec.image} start "
                f"--user '{self.spec.username}' --pass '{self.spec.password}' "
                f"--bind 0.0.0.0:8000 rocksdb:///data/ecb.db"
            )
        deadline = time.monotonic() + wait_timeout_s
        while time.monotonic() < deadline:
            if self.is_reachable():
                return
            time.sleep(0.25)
        raise TimeoutError(
            f"Local SurrealDB ({self.mode}) did not become ready at {self.spec.url} "
            f"within {wait_timeout_s}s."
        )

    def stop(self) -> None:
        """Stop the local SurrealDB server cleanly while preserving persistent disk data."""
        if self._native_proc is not None:
            self._native_proc.terminate()
            try:
                self._native_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._native_proc.kill()
            self._native_proc = None
            return
        if not self._native_bin:
            self._run_wsl(
                f"podman --cgroup-manager=cgroupfs stop -t 10 {self.spec.container_name} "
                "2>/dev/null || true",
                check=False,
            )

    def export_surql(
        self, output_path: Path, *, namespace: str | None = None, database: str | None = None
    ) -> Path:
        """Export a consistent SurrealQL snapshot directly to `output_path`.

        Always writes to a real file path (never stdout `-`) to avoid SurrealDB 2.7.0
        ANSI log lines corrupting the exported SurrealQL script.
        """
        ns = namespace or self.spec.namespace
        db_name = database or self.spec.database
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if self._native_bin:
            subprocess.run(
                [
                    self._native_bin,
                    "export",
                    "--endpoint",
                    self.http_endpoint,
                    "--username",
                    self.spec.username,
                    "--password",
                    self.spec.password,
                    "--namespace",
                    ns,
                    "--database",
                    db_name,
                    str(output_path),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            return output_path

        remote_file = "/data/_ecb_export.surql"
        name = self.spec.container_name
        wsl_tmp = f"/tmp/_ecb_export_{int(time.time() * 1000)}.surql"
        try:
            self._run_wsl(
                f"podman --cgroup-manager=cgroupfs exec {name} /surreal export "
                f"--endpoint http://127.0.0.1:8000 "
                f"--username '{self.spec.username}' --password '{self.spec.password}' "
                f"--namespace '{ns}' --database '{db_name}' '{remote_file}' && "
                f"podman --cgroup-manager=cgroupfs cp {name}:{remote_file} {wsl_tmp}"
            )
            raw = subprocess.run(
                ["wsl", "-d", self.spec.wsl_distro, "-e", "cat", wsl_tmp],
                capture_output=True,
                check=True,
            )
            output_path.write_bytes(raw.stdout)
        finally:
            self._run_wsl(f"rm -f {wsl_tmp}", check=False)
        return output_path

    def import_surql(self, input_path: Path, *, namespace: str, database: str) -> None:
        """Import a SurrealQL snapshot into an explicit target namespace/database."""
        if not input_path.is_file():
            raise FileNotFoundError(f"Export file not found: {input_path}")
        if self._native_bin:
            subprocess.run(
                [
                    self._native_bin,
                    "import",
                    "--endpoint",
                    self.http_endpoint,
                    "--username",
                    self.spec.username,
                    "--password",
                    self.spec.password,
                    "--namespace",
                    namespace,
                    "--database",
                    database,
                    str(input_path),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            return

        name = self.spec.container_name
        ts = int(time.time() * 1000)
        wsl_tmp = f"/tmp/_ecb_import_{ts}.surql"
        remote_file = "/data/_ecb_import.surql"
        try:
            subprocess.run(
                ["wsl", "-d", self.spec.wsl_distro, "-e", "sh", "-c", f"cat > {wsl_tmp}"],
                input=input_path.read_bytes(),
                capture_output=True,
                check=True,
            )
            self._run_wsl(
                f"podman --cgroup-manager=cgroupfs cp {wsl_tmp} {name}:{remote_file} && "
                f"podman --cgroup-manager=cgroupfs exec {name} /surreal import "
                f"--endpoint http://127.0.0.1:8000 "
                f"--username '{self.spec.username}' --password '{self.spec.password}' "
                f"--namespace '{namespace}' --database '{database}' '{remote_file}'"
            )
        finally:
            self._run_wsl(f"rm -f {wsl_tmp}", check=False)
