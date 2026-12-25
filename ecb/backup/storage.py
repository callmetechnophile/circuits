"""Backup storage backends: local directory (staging/tests) and Google Drive plugin CLI."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True, slots=True)
class StoredBackupObject:
    """Metadata returned by a backup storage backend after upload or listing."""

    name: str
    remote_id: str
    size_bytes: int | None = None
    mime_type: str | None = None


class BackupStorageBackend(Protocol):
    """Abstract destination for encrypted ECB backup archives and manifests."""

    backend_name: str

    def ensure_folder(self) -> str: ...
    def list_objects(self) -> list[StoredBackupObject]: ...
    def upload_file(self, local_path: Path, remote_name: str) -> StoredBackupObject: ...
    def download_file(self, remote_id_or_name: str, local_path: Path) -> Path: ...
    def delete_object(self, remote_id_or_name: str) -> None: ...


class LocalDirectoryBackupStorage:
    """Atomic, non-overwriting local directory backup storage (for staging & tests)."""

    backend_name = "local-directory"

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir

    def ensure_folder(self) -> str:
        self.root_dir.mkdir(parents=True, exist_ok=True)
        return str(self.root_dir.resolve())

    def list_objects(self) -> list[StoredBackupObject]:
        if not self.root_dir.is_dir():
            return []
        items: list[StoredBackupObject] = []
        for entry in sorted(self.root_dir.iterdir()):
            if entry.is_file() and not entry.name.endswith(".tmp"):
                items.append(
                    StoredBackupObject(
                        name=entry.name,
                        remote_id=entry.name,
                        size_bytes=entry.stat().st_size,
                    )
                )
        return items

    def upload_file(self, local_path: Path, remote_name: str) -> StoredBackupObject:
        self.ensure_folder()
        dst = self.root_dir / remote_name
        if dst.exists():
            raise FileExistsError(f"Refusing to overwrite existing backup object '{remote_name}'.")
        tmp = dst.with_suffix(dst.suffix + ".tmp")
        shutil.copy2(local_path, tmp)
        tmp.replace(dst)
        return StoredBackupObject(
            name=remote_name,
            remote_id=remote_name,
            size_bytes=dst.stat().st_size,
        )

    def download_file(self, remote_id_or_name: str, local_path: Path) -> Path:
        src = self.root_dir / remote_id_or_name
        if not src.is_file():
            raise FileNotFoundError(f"Backup object not found: {remote_id_or_name}")
        local_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, local_path)
        return local_path

    def delete_object(self, remote_id_or_name: str) -> None:
        target = self.root_dir / remote_id_or_name
        if target.is_file():
            target.unlink()


class GDriveCliBackupStorage:
    """Google Drive backup storage powered by Antigravity's installed `gdrive` plugin CLI.

    Never reads OAuth tokens directly and never calls `empty-trash`.
    Uses exact `readonly` / `mutate` subcommands from the official `gdrive` skill.
    """

    backend_name = "gdrive-cli"

    def __init__(self, folder_name: str = "ECB-Backups", *, folder_id: str | None = None) -> None:
        self.folder_name = folder_name
        self._folder_id = folder_id

    def _run(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        if not shutil.which("gdrive"):
            raise RuntimeError(
                "The 'gdrive' CLI is not available on PATH. Ensure the Antigravity "
                "Google Drive plugin is installed and signed in."
            )
        proc = subprocess.run(["gdrive", *args], capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()
            raise RuntimeError(f"gdrive command failed ({' '.join(args[:2])}): {detail}")
        return proc

    def ensure_folder(self) -> str:
        if self._folder_id:
            return self._folder_id
        res = self._run(
            ["readonly", "search", "--name-exact", self.folder_name, "--type", "folder", "--json"]
        )
        items = json.loads(res.stdout or "[]")
        if isinstance(items, dict):
            items = items.get("files", [])
        for item in items:
            if item.get("name") == self.folder_name and item.get("id"):
                self._folder_id = str(item["id"])
                return self._folder_id
        created = self._run(["mutate", "mkdir", self.folder_name])
        # Extract folder ID if printed as JSON or re-search cleanly
        try:
            payload = json.loads(created.stdout)
            if isinstance(payload, dict) and payload.get("id"):
                self._folder_id = str(payload["id"])
                return self._folder_id
        except Exception:
            pass
        verify = self._run(
            ["readonly", "search", "--name-exact", self.folder_name, "--type", "folder", "--json"]
        )
        items2 = json.loads(verify.stdout or "[]")
        if isinstance(items2, dict):
            items2 = items2.get("files", [])
        if items2 and items2[0].get("id"):
            self._folder_id = str(items2[0]["id"])
            return self._folder_id
        raise RuntimeError(f"Failed to resolve created Google Drive folder '{self.folder_name}'.")

    def list_objects(self) -> list[StoredBackupObject]:
        fid = self.ensure_folder()
        res = self._run(["readonly", "ls", fid, "--json"])
        items = json.loads(res.stdout or "[]")
        if isinstance(items, dict):
            items = items.get("files", [])
        return [
            StoredBackupObject(
                name=str(item.get("name", "")),
                remote_id=str(item.get("id", "")),
                size_bytes=int(item["size"]) if item.get("size") is not None else None,
                mime_type=item.get("mimeType"),
            )
            for item in items
            if item.get("id")
        ]

    def upload_file(self, local_path: Path, remote_name: str) -> StoredBackupObject:
        fid = self.ensure_folder()
        existing = {o.name for o in self.list_objects()}
        if remote_name in existing:
            raise FileExistsError(
                f"Refusing to overwrite existing Google Drive backup object '{remote_name}'."
            )
        staged = local_path
        if local_path.name != remote_name:
            staged = local_path.parent / remote_name
            shutil.copy2(local_path, staged)
        try:
            self._run(["mutate", "upload", str(staged), "--parent", fid])
        finally:
            if staged != local_path and staged.exists():
                staged.unlink()
        for obj in self.list_objects():
            if obj.name == remote_name:
                return obj
        raise RuntimeError(f"Uploaded '{remote_name}' but could not verify it in Google Drive.")

    def download_file(self, remote_id_or_name: str, local_path: Path) -> Path:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        self._run(["readonly", "download", remote_id_or_name, "--out", str(local_path)])
        if not local_path.is_file():
            raise RuntimeError(f"Download reported success but file missing: {local_path}")
        return local_path

    def delete_object(self, remote_id_or_name: str) -> None:
        # Safe soft-delete via trash; never calls empty-trash.
        self._run(["mutate", "trash", remote_id_or_name])
