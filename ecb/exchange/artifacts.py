"""Export/import of approved ECB context artifacts in deterministic Markdown+JSON format."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ecb.domain.enums import EntityType, RecordState
from ecb.domain.exceptions import ConflictError, ValidationDomainError
from ecb.domain.models import (
    SCHEMA_VERSION,
    DecisionDTO,
    HandoffDTO,
    ImplementationReportDTO,
    SpecificationDTO,
)
from ecb.logging import redact_string, redact_value

_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")
_EXPORTABLE_STATES = frozenset({RecordState.APPROVED, RecordState.FROZEN, RecordState.SUPERSEDED})

# Explicit DB-only vs Git-mirrored classification (M5 policy).
MIRRORED_ENTITY_TYPES: frozenset[EntityType] = frozenset(
    {
        EntityType.SPECIFICATION,
        EntityType.DECISION,
        EntityType.IMPLEMENTATION_REPORT,
        EntityType.HANDOFF,
    }
)
DATABASE_ONLY_ENTITY_TYPES: frozenset[EntityType] = frozenset(
    {
        EntityType.CLIENT_CREDENTIAL,
        EntityType.PROJECT_MEMBERSHIP,
        EntityType.SYNC_EVENT,
        EntityType.CONFLICT,
    }
)


class ArtifactMetadata(BaseModel):
    """Provenance header embedded at the top of every exported Markdown artifact."""

    model_config = ConfigDict(frozen=True)

    schema_version: str = SCHEMA_VERSION
    project_id: str
    project_slug: str
    entity_type: EntityType
    record_id: str
    key: str
    revision: int = Field(ge=1)
    state: str | None = None
    event_id: str | None = None
    commit_sha: str | None = None
    author_client_id: str
    created_at: str
    content_sha256: str = Field(min_length=64, max_length=64)


@dataclass(frozen=True, slots=True)
class ExportedArtifact:
    relative_path: str
    markdown: str
    metadata: ArtifactMetadata


def _safe_slug(value: str) -> str:
    cleaned = _SAFE_SEGMENT_RE.sub("-", value.strip()).strip("-.")
    if not cleaned:
        raise ValidationDomainError(f"Cannot derive safe artifact path segment from '{value}'.")
    return cleaned


def _body_hash(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _format_markdown(metadata: dict[str, Any], body: str) -> str:
    meta_json = json.dumps(metadata, sort_keys=True, indent=2, ensure_ascii=True)
    return f"<!-- ECB_ARTIFACT_META\n{meta_json}\n-->\n\n{body.rstrip()}\n"


def _ensure_safe_relative_path(rel_path: str) -> str:
    parts = Path(rel_path).parts
    if not parts or parts[0].startswith(("/", "\\")) or ".." in parts:
        raise ValidationDomainError(f"Unsafe artifact path rejected: '{rel_path}'.")
    if parts[0] != "ecb-artifacts":
        raise ValidationDomainError(
            "Artifacts must stay under 'ecb-artifacts/' to avoid overwriting user docs."
        )
    return "/".join(parts)


def export_specification(
    spec: SpecificationDTO,
    *,
    project_slug: str,
    event_id: str | None = None,
    allow_draft: bool = False,
) -> ExportedArtifact:
    if not allow_draft and spec.state not in _EXPORTABLE_STATES:
        raise ValidationDomainError(
            f"Only APPROVED/FROZEN/SUPERSEDED specifications may be mirrored "
            f"(got '{spec.state.value}')."
        )
    safe_proj = _safe_slug(project_slug)
    safe_key = _safe_slug(spec.key)
    rel_path = _ensure_safe_relative_path(
        f"ecb-artifacts/{safe_proj}/specs/{safe_key}-r{spec.revision}.md"
    )
    redacted_title = redact_string(spec.title)
    redacted_body = redact_string(spec.body)
    body = (
        f"# {redacted_title}\n\n"
        f"- **Key:** `{spec.key}`\n"
        f"- **State:** `{spec.state.value}`\n"
        f"- **Revision:** `{spec.revision}`\n"
        f"- **Supersedes:** `{spec.supersedes_id or 'none'}`\n"
        f"- **Superseded By:** `{spec.superseded_by_id or 'none'}`\n\n"
        f"## Specification\n\n{redacted_body}\n"
    )
    meta = ArtifactMetadata(
        project_id=spec.project_id,
        project_slug=safe_proj,
        entity_type=EntityType.SPECIFICATION,
        record_id=spec.id,
        key=spec.key,
        revision=spec.revision,
        state=spec.state.value,
        event_id=event_id,
        commit_sha=None,
        author_client_id=spec.author_client_id,
        created_at=spec.created_at.isoformat(),
        content_sha256=_body_hash(body),
    )
    return ExportedArtifact(
        relative_path=rel_path,
        markdown=_format_markdown(meta.model_dump(mode="json"), body),
        metadata=meta,
    )


def export_decision(
    decision: DecisionDTO,
    *,
    project_slug: str,
    event_id: str | None = None,
    allow_draft: bool = False,
) -> ExportedArtifact:
    if not allow_draft and decision.state not in _EXPORTABLE_STATES:
        raise ValidationDomainError(
            f"Only APPROVED/FROZEN/SUPERSEDED decisions may be mirrored "
            f"(got '{decision.state.value}')."
        )
    safe_proj = _safe_slug(project_slug)
    safe_key = _safe_slug(decision.key)
    rel_path = _ensure_safe_relative_path(
        f"ecb-artifacts/{safe_proj}/decisions/{safe_key}-r{decision.revision}.md"
    )
    body = (
        f"# {redact_string(decision.title)}\n\n"
        f"- **Key:** `{decision.key}`\n"
        f"- **State:** `{decision.state.value}`\n"
        f"- **Revision:** `{decision.revision}`\n"
        f"- **Supersedes:** `{decision.supersedes_id or 'none'}`\n"
        f"- **Superseded By:** `{decision.superseded_by_id or 'none'}`\n\n"
        f"## Rationale\n\n{redact_string(decision.rationale)}\n\n"
        f"## Consequences\n\n{redact_string(decision.consequences or 'None recorded.')}\n"
    )
    meta = ArtifactMetadata(
        project_id=decision.project_id,
        project_slug=safe_proj,
        entity_type=EntityType.DECISION,
        record_id=decision.id,
        key=decision.key,
        revision=decision.revision,
        state=decision.state.value,
        event_id=event_id,
        commit_sha=None,
        author_client_id=decision.author_client_id,
        created_at=decision.created_at.isoformat(),
        content_sha256=_body_hash(body),
    )
    return ExportedArtifact(
        relative_path=rel_path,
        markdown=_format_markdown(meta.model_dump(mode="json"), body),
        metadata=meta,
    )


def export_implementation_report(
    report: ImplementationReportDTO,
    *,
    project_slug: str,
    event_id: str | None = None,
) -> ExportedArtifact:
    safe_proj = _safe_slug(project_slug)
    safe_id = _safe_slug(report.id)
    rel_path = _ensure_safe_relative_path(f"ecb-artifacts/{safe_proj}/reports/{safe_id}.md")
    files_md = "\n".join(f"- `{redact_string(f)}`" for f in report.changed_files) or "- None"
    limits_md = (
        "\n".join(f"- {redact_string(item)}" for item in report.known_limitations) or "- None"
    )
    body = (
        f"# {redact_string(report.title)}\n\n"
        f"- **Commit SHA:** `{report.commit_sha or 'uncommitted'}`\n"
        f"- **Branch:** `{report.branch or 'unknown'}`\n"
        f"- **Handoff ID:** `{report.handoff_id or 'none'}`\n\n"
        f"## Summary\n\n{redact_string(report.summary)}\n\n"
        f"## Changed Files\n\n{files_md}\n\n"
        f"## Verification\n\n{redact_string(report.verification_summary or 'Not recorded.')}\n\n"
        f"## Known Limitations\n\n{limits_md}\n"
    )
    meta = ArtifactMetadata(
        project_id=report.project_id,
        project_slug=safe_proj,
        entity_type=EntityType.IMPLEMENTATION_REPORT,
        record_id=report.id,
        key=report.id,
        revision=report.revision,
        state=None,
        event_id=event_id,
        commit_sha=report.commit_sha,
        author_client_id=report.author_client_id,
        created_at=report.created_at.isoformat(),
        content_sha256=_body_hash(body),
    )
    return ExportedArtifact(
        relative_path=rel_path,
        markdown=_format_markdown(meta.model_dump(mode="json"), body),
        metadata=meta,
    )


def export_handoff(
    handoff: HandoffDTO,
    *,
    project_slug: str,
    event_id: str | None = None,
) -> ExportedArtifact:
    safe_proj = _safe_slug(project_slug)
    safe_id = _safe_slug(handoff.id)
    rel_path = _ensure_safe_relative_path(f"ecb-artifacts/{safe_proj}/handoffs/{safe_id}.md")
    criteria = (
        "\n".join(f"- [ ] {redact_string(c)}" for c in handoff.acceptance_criteria) or "- None"
    )
    body = (
        f"# {redact_string(handoff.title)}\n\n"
        f"- **Status:** `{handoff.status.value}`\n"
        f"- **Target Client:** `{handoff.target_client}`\n"
        f"- **Revision:** `{handoff.revision}`\n\n"
        f"## Summary\n\n{redact_string(handoff.summary)}\n\n"
        f"## Acceptance Criteria\n\n{criteria}\n"
    )
    meta = ArtifactMetadata(
        project_id=handoff.project_id,
        project_slug=safe_proj,
        entity_type=EntityType.HANDOFF,
        record_id=handoff.id,
        key=handoff.id,
        revision=handoff.revision,
        state=handoff.status.value,
        event_id=event_id,
        commit_sha=None,
        author_client_id=handoff.author_client_id,
        created_at=handoff.created_at.isoformat(),
        content_sha256=_body_hash(body),
    )
    return ExportedArtifact(
        relative_path=rel_path,
        markdown=_format_markdown(meta.model_dump(mode="json"), body),
        metadata=meta,
    )


def parse_artifact_markdown(markdown: str) -> tuple[ArtifactMetadata, str]:
    """Parse and integrity-verify an exported ECB Markdown artifact."""
    marker = "<!-- ECB_ARTIFACT_META\n"
    end_marker = "\n-->\n\n"
    if not markdown.startswith(marker):
        raise ValidationDomainError("Artifact missing ECB_ARTIFACT_META provenance header.")
    end_idx = markdown.find(end_marker)
    if end_idx == -1:
        raise ValidationDomainError("Malformed ECB_ARTIFACT_META header terminator.")
    raw_json = markdown[len(marker) : end_idx]
    body = markdown[end_idx + len(end_marker) :]
    try:
        meta_dict = redact_value(json.loads(raw_json))
    except json.JSONDecodeError as exc:
        raise ValidationDomainError("Artifact metadata header is not valid JSON.") from exc
    meta = ArtifactMetadata.model_validate(meta_dict)
    actual_hash = _body_hash(body)
    if actual_hash != meta.content_sha256:
        raise ValidationDomainError(
            "Artifact content SHA-256 mismatch; file may have been modified or corrupted."
        )
    return meta, body


class LocalArtifactMirror:
    """Writes and reads exported artifacts under a local repository root without overwrites."""

    def __init__(self, repo_root: Path) -> None:
        self._root = repo_root.resolve()

    def write(self, artifact: ExportedArtifact, *, expected_sha256: str | None = None) -> Path:
        safe_rel = _ensure_safe_relative_path(artifact.relative_path)
        target = (self._root / safe_rel).resolve()
        if not target.is_relative_to(self._root):
            raise ValidationDomainError("Artifact target escapes repository root.")
        if target.exists():
            existing_text = target.read_text(encoding="utf-8")
            existing_hash = _body_hash(existing_text)
            new_hash = _body_hash(artifact.markdown)
            if existing_hash == new_hash:
                return target  # Idempotent no-op
            if expected_sha256 is None or existing_hash != expected_sha256:
                raise ConflictError(
                    f"Concurrent modification detected at '{safe_rel}'; "
                    "refusing to overwrite existing artifact."
                )
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(artifact.markdown)
        return target

    def read(self, relative_path: str) -> tuple[ArtifactMetadata, str]:
        safe_rel = _ensure_safe_relative_path(relative_path)
        target = (self._root / safe_rel).resolve()
        if not target.is_relative_to(self._root):
            raise ValidationDomainError("Artifact path escapes repository root.")
        return parse_artifact_markdown(target.read_text(encoding="utf-8"))
