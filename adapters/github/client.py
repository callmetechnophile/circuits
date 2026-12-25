"""Least-privilege GitHub REST adapter with non-destructive defaults and conflict detection."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any

import httpx

from ecb.domain.exceptions import AuthorizationError, ConflictError, ValidationDomainError


@dataclass(frozen=True, slots=True)
class GitHubConfig:
    repo: str  # "owner/name"
    token: str = ""
    default_branch: str = "main"
    allow_push: bool = False
    allow_pr: bool = False
    api_base_url: str = "https://api.github.com"


@dataclass(frozen=True, slots=True)
class GitHubFile:
    path: str
    sha: str
    content: str


class GitHubArtifactAdapter:
    """Thin GitHub Contents/Branches/PR adapter that refuses destructive force-pushes."""

    def __init__(
        self,
        config: GitHubConfig,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout_s: float = 15.0,
    ) -> None:
        if "/" not in config.repo:
            raise ValidationDomainError("GitHub repo must be in 'owner/name' format.")
        self._cfg = config
        self._transport = transport
        self._timeout_s = timeout_s

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._cfg.token:
            headers["Authorization"] = f"Bearer {self._cfg.token}"
        return headers

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self._cfg.api_base_url.rstrip("/"),
            headers=self._headers(),
            timeout=self._timeout_s,
            transport=self._transport,
        )

    def _raise_for_status(self, resp: httpx.Response, action: str) -> None:
        if resp.status_code in (401, 403):
            raise AuthorizationError(
                f"GitHub permission failure during {action} (HTTP {resp.status_code}). "
                "Verify fine-grained token scopes or GitHub App installation permissions."
            )
        if resp.status_code in (409, 422):
            raise ConflictError(
                f"GitHub conflict during {action} (HTTP {resp.status_code}); "
                "refusing to force-push or overwrite concurrent changes."
            )
        resp.raise_for_status()

    def get_file(self, path: str, *, ref: str | None = None) -> GitHubFile | None:
        branch = ref or self._cfg.default_branch
        with self._client() as client:
            resp = client.get(
                f"/repos/{self._cfg.repo}/contents/{path.lstrip('/')}",
                params={"ref": branch},
            )
            if resp.status_code == 404:
                return None
            self._raise_for_status(resp, f"get_file({path})")
            data = resp.json()
            decoded = base64.b64decode(data["content"]).decode("utf-8")
            return GitHubFile(path=data["path"], sha=data["sha"], content=decoded)

    def put_file(
        self,
        path: str,
        content: str,
        *,
        message: str,
        branch: str | None = None,
        expected_sha: str | None = None,
    ) -> dict[str, Any]:
        if not self._cfg.allow_push:
            raise AuthorizationError(
                "GitHub push is disabled by default (set ECB_GITHUB_ALLOW_PUSH=true to enable)."
            )
        target_branch = branch or self._cfg.default_branch
        body: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": target_branch,
        }
        if expected_sha is not None:
            body["sha"] = expected_sha
        with self._client() as client:
            resp = client.put(f"/repos/{self._cfg.repo}/contents/{path.lstrip('/')}", json=body)
            self._raise_for_status(resp, f"put_file({path})")
            return dict(resp.json())

    def create_branch(self, branch_name: str, *, base_sha: str) -> dict[str, Any]:
        if not self._cfg.allow_push:
            raise AuthorizationError(
                "GitHub branch creation disabled (set ECB_GITHUB_ALLOW_PUSH=true to enable)."
            )
        with self._client() as client:
            resp = client.post(
                f"/repos/{self._cfg.repo}/git/refs",
                json={"ref": f"refs/heads/{branch_name}", "sha": base_sha},
            )
            self._raise_for_status(resp, f"create_branch({branch_name})")
            return dict(resp.json())

    def create_pull_request(
        self,
        *,
        title: str,
        body: str,
        head: str,
        base: str | None = None,
    ) -> dict[str, Any]:
        if not self._cfg.allow_pr:
            raise AuthorizationError(
                "GitHub PR creation disabled (set ECB_GITHUB_ALLOW_PR=true to enable)."
            )
        with self._client() as client:
            resp = client.post(
                f"/repos/{self._cfg.repo}/pulls",
                json={
                    "title": title,
                    "body": body,
                    "head": head,
                    "base": base or self._cfg.default_branch,
                },
            )
            self._raise_for_status(resp, f"create_pull_request({head})")
            return dict(resp.json())
