# GitHub and ChatGPT-Compatible Context Exchange

## Mirroring Policy

| Data Class | Mirrored to Git? | Reason |
|---|---|---|
| Approved / Frozen / Superseded `specifications` | Yes | Shareable authoritative requirements |
| Approved / Frozen / Superseded `decisions` | Yes | Shareable architectural decision records |
| `implementation_reports` | Yes | Commit-linked engineering evidence |
| `handoffs` | Yes | Cross-environment work packages |
| `DRAFT` / `PROPOSED` / `REJECTED` records | No (by default) | Work-in-progress noise excluded |
| `client_credentials`, `project_memberships` | **Never** | Secrets / auth metadata |
| `sync_events`, `sync_conflicts`, raw logs | **Never** | Operational internals |
| Unrestricted repository source code | **Never** | Git itself remains source authority |

Every exported Markdown artifact lives under `ecb-artifacts/<project-slug>/`, carries a JSON `ECB_ARTIFACT_META` header with `schema_version`, `record_id`, `revision`, `event_id`, `commit_sha`, and `content_sha256`, and runs through secret redaction before output.

## Least-Privilege GitHub Configuration

- Prefer a **GitHub App installation token** or a **fine-grained Personal Access Token (PAT)** scoped to a single repository.
- Minimum scopes:
  - Read-only fallback: `Contents: Read`
  - Artifact publishing (`ECB_GITHUB_ALLOW_PUSH=true`): `Contents: Read and Write`
  - PR workflow (`ECB_GITHUB_ALLOW_PR=true`): `Pull requests: Read and Write`
- Push and PR creation are **disabled by default**. Force-pushing is never implemented; HTTP `409`/`422` SHA mismatches raise `ConflictError`.
- Never hardcode tokens. Inject via `ECB_GITHUB_TOKEN` (`.env` or secrets manager).
- **Rotation & revocation:** Rotate fine-grained PATs or GitHub App keys every 90 days; revoke immediately in GitHub Settings → Developer settings if exposed, then update `ECB_GITHUB_TOKEN` and restart the worker.

## ChatGPT Fallback Workflow (Without Native Custom MCP)

Do **not** assume ChatGPT Go or every ChatGPT workspace supports connecting directly to an arbitrary custom remote MCP server.

The supported fallback exchange path is:
1. Export approved specifications, decisions, handoffs, and commit-linked implementation reports into `ecb-artifacts/<project-slug>/` on GitHub.
2. Connect ChatGPT to the GitHub repository via its built-in GitHub integration (or upload/share the versioned Markdown artifact).
3. ChatGPT reads those versioned, provenance-tagged Markdown files to plan the next milestone or review implementation evidence.

**Important distinction:** This repository-backed workflow provides asynchronous, versioned artifact exchange. It is **not** live bidirectional MCP connectivity to the ECB database. The remote Streamable HTTP MCP endpoint (`/mcp`) remains client-neutral for any MCP-compatible client.
