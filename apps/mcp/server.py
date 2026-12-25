"""Thin MCP server exposing tested ECB application services via stdio or Streamable HTTP.

Uses the official MCP Python SDK (`mcp==1.30.0`, `FastMCP`).
No domain logic lives in tool handlers; all calls delegate to `ServiceContainer`.
"""

from __future__ import annotations

import contextvars
import json
import logging
import time
from collections.abc import Callable
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from ecb.domain.enums import ConflictStatus, EntityType, OperationType, RecordState
from ecb.domain.exceptions import DomainError
from ecb.domain.models import (
    ContextRecordCreate,
    ContextRecordRevise,
    DecisionCreate,
    DecisionSupersede,
    DecisionTransition,
    ProjectCreate,
    ProjectUpdate,
    SpecificationCreate,
    SpecificationSupersede,
    SpecificationTransition,
    WorkspaceCreate,
    new_uuid,
)
from ecb.logging import log_event
from ecb.security.context import CallerContext
from ecb.services.container import ServiceContainer
from ecb.synchronization.engine import HttpCloudTransport

_logger = logging.getLogger("ecb.mcp")

# ContextVar populated by HTTP auth middleware for Streamable HTTP requests,
# or by stdio fallback resolver for local stdio sessions.
current_caller_var: contextvars.ContextVar[CallerContext | None] = contextvars.ContextVar(
    "ecb_current_caller", default=None
)


def _dump(obj: Any) -> dict[str, Any]:
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")  # type: ignore[no-any-return]
    return dict(obj)


def _execute_tool(
    operation: str,
    get_caller: Callable[[], CallerContext],
    fn: Callable[[CallerContext], dict[str, Any]],
    *,
    project_id: str | None = None,
) -> dict[str, Any]:
    caller = get_caller()
    request_id = caller.request_id or new_uuid()
    started = time.perf_counter()
    try:
        result = fn(caller)
        duration_ms = (time.perf_counter() - started) * 1000.0
        log_event(
            _logger,
            logging.INFO,
            f"mcp tool succeeded: {operation}",
            request_id=request_id,
            project_id=project_id,
            client_id=caller.client_id,
            operation=operation,
            result="ok",
            duration_ms=duration_ms,
        )
        return result
    except DomainError as exc:
        duration_ms = (time.perf_counter() - started) * 1000.0
        log_event(
            _logger,
            logging.WARNING,
            f"mcp tool domain error: {operation}: {exc.code}",
            request_id=request_id,
            project_id=project_id,
            client_id=caller.client_id,
            operation=operation,
            result=exc.code,
            duration_ms=duration_ms,
        )
        raise ToolError(f"{exc.code}: {exc.message}") from exc
    except Exception as exc:
        duration_ms = (time.perf_counter() - started) * 1000.0
        log_event(
            _logger,
            logging.ERROR,
            f"mcp tool unexpected error: {operation}",
            request_id=request_id,
            project_id=project_id,
            client_id=caller.client_id,
            operation=operation,
            result="INTERNAL_ERROR",
            duration_ms=duration_ms,
        )
        raise ToolError(f"INTERNAL_ERROR: {type(exc).__name__}: {exc}") from exc


def create_mcp_server(
    container: ServiceContainer,
    *,
    default_caller_factory: Callable[[], CallerContext] | None = None,
    allowed_hosts: list[str] | None = None,
) -> FastMCP:
    """Create and configure a FastMCP server bound to the given ServiceContainer."""

    def _resolve_caller() -> CallerContext:
        ctx_caller = current_caller_var.get()
        if ctx_caller is not None:
            return ctx_caller
        if default_caller_factory is not None:
            return default_caller_factory()
        raise ToolError("UNAUTHORIZED: No authenticated caller context available.")

    hosts = allowed_hosts or container.settings.allowed_hosts_list
    expanded_hosts = list(hosts)
    for host in hosts:
        if ":" not in host:
            expanded_hosts.append(f"{host}:*")

    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=expanded_hosts,
    )

    mcp = FastMCP(
        name="engineering-context-bridge",
        instructions=(
            "ECB (Engineering Context Bridge) provides project-scoped specifications, decisions, "
            "versioned context records, and audit history. Always identify the target project "
            "explicitly; frozen records are immutable and require explicit supersession."
        ),
        transport_security=transport_security,
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
    )

    # ------------------------------------------------------------------
    # Project tools
    # ------------------------------------------------------------------

    @mcp.tool()
    def project_list() -> dict[str, Any]:
        """List all ECB projects accessible to the authenticated client."""
        return _execute_tool(
            "project_list",
            _resolve_caller,
            lambda c: {"projects": [_dump(p) for p in container.projects.list_projects(c)]},
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def project_register(
        slug: str,
        name: str,
        description: str = "",
        repo_url: str | None = None,
        default_branch: str = "main",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Register a new isolated engineering project in ECB."""
        payload = ProjectCreate(
            slug=slug,
            name=name,
            description=description,
            repo_url=repo_url,
            default_branch=default_branch,
            metadata=metadata or {},
        )
        return _execute_tool(
            "project_register",
            _resolve_caller,
            lambda c: _dump(container.projects.register(c, payload)),
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def project_get(project_id: str) -> dict[str, Any]:
        """Retrieve a project by UUID (enforces project isolation)."""
        return _execute_tool(
            "project_get",
            _resolve_caller,
            lambda c: _dump(container.projects.get(c, project_id)),
            project_id=project_id,
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def project_update(
        project_id: str,
        expected_revision: int,
        name: str | None = None,
        description: str | None = None,
        repo_url: str | None = None,
        default_branch: str | None = None,
        metadata: dict[str, Any] | None = None,
        is_archived: bool | None = None,
    ) -> dict[str, Any]:
        """Update project metadata using optimistic concurrency control."""
        payload = ProjectUpdate(
            expected_revision=expected_revision,
            name=name,
            description=description,
            repo_url=repo_url,
            default_branch=default_branch,
            metadata=metadata,
            is_archived=is_archived,
        )
        return _execute_tool(
            "project_update",
            _resolve_caller,
            lambda c: _dump(container.projects.update(c, project_id, payload)),
            project_id=project_id,
        )

    # ------------------------------------------------------------------
    # Workspace tools (explicit binding & canonical resolution)
    # ------------------------------------------------------------------

    @mcp.tool()
    def workspace_register(
        project_id: str,
        name: str,
        local_path: str,
        repo_identity: str | None = None,
        host_label: str = "local",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Explicitly bind a local workspace path and/or canonical repo identity to a project."""
        payload = WorkspaceCreate(
            project_id=project_id,
            name=name,
            local_path=local_path,
            repo_identity=repo_identity,
            host_label=host_label,
            metadata=metadata or {},
        )
        return _execute_tool(
            "workspace_register",
            _resolve_caller,
            lambda c: _dump(container.workspaces.register(c, payload)),
            project_id=project_id,
        )

    @mcp.tool()
    def workspace_list(project_id: str | None = None) -> dict[str, Any]:
        """List registered workspaces accessible to the caller."""
        return _execute_tool(
            "workspace_list",
            _resolve_caller,
            lambda c: {
                "workspaces": [
                    _dump(w) for w in container.workspaces.list_accessible(c, project_id=project_id)
                ]
            },
            project_id=project_id,
        )

    @mcp.tool()
    def workspace_resolve(
        local_path: str | None = None,
        repo_identity: str | None = None,
    ) -> dict[str, Any]:
        """Resolve a workspace path or canonical repo URL to its bound project."""

        def _run(c: CallerContext) -> dict[str, Any]:
            ws, proj = container.workspaces.resolve(
                c, local_path=local_path, repo_identity=repo_identity
            )
            return {"workspace": _dump(ws), "project": _dump(proj)}

        return _execute_tool("workspace_resolve", _resolve_caller, _run)  # type: ignore[no-any-return]

    # ------------------------------------------------------------------
    # Context tools
    # ------------------------------------------------------------------

    @mcp.tool()
    def context_publish(
        project_id: str,
        key: str,
        title: str,
        content: str,
        category: str = "note",
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        provenance_ref: str | None = None,
    ) -> dict[str, Any]:
        """Publish a new context record (or new revision if key exists)."""
        payload = ContextRecordCreate(
            project_id=project_id,
            key=key,
            title=title,
            content=content,
            category=category,
            tags=tags or [],
            metadata=metadata or {},
            provenance_ref=provenance_ref,
        )
        return _execute_tool(
            "context_publish",
            _resolve_caller,
            lambda c: _dump(container.context.publish(c, payload)),
            project_id=project_id,
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def context_revise(
        record_id: str,
        expected_revision: int,
        content: str,
        title: str | None = None,
        category: str | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        provenance_ref: str | None = None,
    ) -> dict[str, Any]:
        """Create a new revision of an existing context record."""
        payload = ContextRecordRevise(
            expected_revision=expected_revision,
            title=title,
            content=content,
            category=category,
            tags=tags,
            metadata=metadata,
            provenance_ref=provenance_ref,
        )
        return _execute_tool(
            "context_revise",
            _resolve_caller,
            lambda c: _dump(container.context.revise(c, record_id, payload)),
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def context_get(record_id: str) -> dict[str, Any]:
        """Get a context record by UUID."""
        return _execute_tool(
            "context_get",
            _resolve_caller,
            lambda c: _dump(container.context.get(c, record_id)),
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def context_search(
        project_id: str,
        query: str,
        category: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Search latest context records scoped to a single project."""
        return _execute_tool(
            "context_search",
            _resolve_caller,
            lambda c: {
                "records": [
                    _dump(r)
                    for r in container.context.search(
                        c, project_id, query, category=category, limit=limit
                    )
                ]
            },
            project_id=project_id,
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def context_history(project_id: str, key_or_lineage: str) -> dict[str, Any]:
        """Retrieve revision history for a context key or lineage ID."""
        return _execute_tool(
            "context_history",
            _resolve_caller,
            lambda c: {
                "records": [
                    _dump(r) for r in container.context.history(c, project_id, key_or_lineage)
                ]
            },
            project_id=project_id,
        )  # type: ignore[no-any-return]

    # ------------------------------------------------------------------
    # Specification tools
    # ------------------------------------------------------------------

    @mcp.tool()
    def spec_publish(
        project_id: str,
        key: str,
        title: str,
        body: str,
        state: str = "DRAFT",
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a new specification (DRAFT or PROPOSED) inside a project."""
        payload = SpecificationCreate(
            project_id=project_id,
            key=key,
            title=title,
            body=body,
            state=RecordState(state),
            tags=tags or [],
            metadata=metadata or {},
        )
        return _execute_tool(
            "spec_publish",
            _resolve_caller,
            lambda c: _dump(container.specs.create(c, payload)),
            project_id=project_id,
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def spec_get(spec_id: str) -> dict[str, Any]:
        """Retrieve a specification by UUID."""
        return _execute_tool(
            "spec_get",
            _resolve_caller,
            lambda c: _dump(container.specs.get(c, spec_id)),
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def spec_transition(
        spec_id: str,
        expected_revision: int,
        target_state: str,
        reason: str = "",
    ) -> dict[str, Any]:
        """Transition a specification's lifecycle state."""
        payload = SpecificationTransition(
            expected_revision=expected_revision,
            target_state=RecordState(target_state),
            reason=reason,
        )
        return _execute_tool(
            "spec_transition",
            _resolve_caller,
            lambda c: _dump(container.specs.transition(c, spec_id, payload)),
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def spec_supersede(
        spec_id: str,
        title: str,
        body: str,
        reason: str,
        new_state: str = "PROPOSED",
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Explicitly supersede a specification with a new revision while preserving history."""
        payload = SpecificationSupersede(
            title=title,
            body=body,
            reason=reason,
            new_state=RecordState(new_state),
            tags=tags,
            metadata=metadata,
        )
        return _execute_tool(
            "spec_supersede",
            _resolve_caller,
            lambda c: _dump(container.specs.supersede(c, spec_id, payload)),
        )  # type: ignore[no-any-return]

    # ------------------------------------------------------------------
    # Decision tools
    # ------------------------------------------------------------------

    @mcp.tool()
    def decision_create(
        project_id: str,
        key: str,
        title: str,
        rationale: str,
        consequences: str = "",
        state: str = "DRAFT",
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a new engineering decision (DRAFT or PROPOSED) inside a project."""
        payload = DecisionCreate(
            project_id=project_id,
            key=key,
            title=title,
            rationale=rationale,
            consequences=consequences,
            state=RecordState(state),
            tags=tags or [],
            metadata=metadata or {},
        )
        return _execute_tool(
            "decision_create",
            _resolve_caller,
            lambda c: _dump(container.decisions.create(c, payload)),
            project_id=project_id,
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def decision_get(decision_id: str) -> dict[str, Any]:
        """Retrieve a decision by UUID."""
        return _execute_tool(
            "decision_get",
            _resolve_caller,
            lambda c: _dump(container.decisions.get(c, decision_id)),
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def decision_transition(
        decision_id: str,
        expected_revision: int,
        target_state: str,
        reason: str = "",
    ) -> dict[str, Any]:
        """Transition a decision's lifecycle state."""
        payload = DecisionTransition(
            expected_revision=expected_revision,
            target_state=RecordState(target_state),
            reason=reason,
        )
        return _execute_tool(
            "decision_transition",
            _resolve_caller,
            lambda c: _dump(container.decisions.transition(c, decision_id, payload)),
        )  # type: ignore[no-any-return]

    @mcp.tool()
    def decision_supersede(
        decision_id: str,
        title: str,
        rationale: str,
        reason: str,
        consequences: str = "",
        new_state: str = "PROPOSED",
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Explicitly supersede a decision with a new revision while preserving history."""
        payload = DecisionSupersede(
            title=title,
            rationale=rationale,
            consequences=consequences,
            reason=reason,
            new_state=RecordState(new_state),
            tags=tags,
            metadata=metadata,
        )
        return _execute_tool(
            "decision_supersede",
            _resolve_caller,
            lambda c: _dump(container.decisions.supersede(c, decision_id, payload)),
        )  # type: ignore[no-any-return]

    # ------------------------------------------------------------------
    # Audit tool
    # ------------------------------------------------------------------

    @mcp.tool()
    def audit_query(
        project_id: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        actor_client_id: str | None = None,
        operation: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        """Query append-only audit events scoped to authorized projects."""
        et = EntityType(entity_type) if entity_type else None
        op = OperationType(operation) if operation else None
        return _execute_tool(
            "audit_query",
            _resolve_caller,
            lambda c: {
                "events": [
                    _dump(ev)
                    for ev in container.audit.query(
                        c,
                        project_id=project_id,
                        entity_type=et,
                        entity_id=entity_id,
                        actor_client_id=actor_client_id,
                        operation=op,
                        limit=limit,
                    )
                ]
            },
            project_id=project_id,
        )

    # ------------------------------------------------------------------
    # Synchronization & conflict tools
    # ------------------------------------------------------------------

    @mcp.tool()
    def sync_status(project_id: str | None = None) -> dict[str, Any]:
        """Inspect outbox queue counts, failures, and open conflict count."""
        return _execute_tool(
            "sync_status",
            _resolve_caller,
            lambda c: container.sync.status(c, project_id=project_id),
            project_id=project_id,
        )

    @mcp.tool()
    def sync_trigger(project_id: str | None = None, ignore_backoff: bool = False) -> dict[str, Any]:
        """Trigger a sync pass to the configured cloud API URL."""

        def _run(c: CallerContext) -> dict[str, Any]:
            cloud_url = container.settings.cloud_api_url
            api_key = container.settings.client_api_key
            if not cloud_url or not api_key or api_key.startswith("CHANGE_ME"):
                from ecb.domain.exceptions import ValidationDomainError

                raise ValidationDomainError(
                    "Cloud sync is not configured (set ECB_CLOUD_API_URL and ECB_CLIENT_API_KEY)."
                )
            transport = HttpCloudTransport(cloud_url, api_key)
            summary = container.sync.trigger(
                c, transport, project_id=project_id, ignore_backoff=ignore_backoff
            )
            return {
                "attempted": summary.attempted,
                "acknowledged": summary.acknowledged,
                "duplicates": summary.duplicates,
                "conflicts": summary.conflicts,
                "retried": summary.retried,
                "dead_lettered": summary.dead_lettered,
                "out_of_order": summary.out_of_order,
                "duration_ms": summary.duration_ms,
                "errors": summary.errors,
            }

        return _execute_tool("sync_trigger", _resolve_caller, _run, project_id=project_id)

    @mcp.tool()
    def conflict_list(
        project_id: str,
        status: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        """List preserved sync/revision conflicts for a project."""
        st = ConflictStatus(status) if status else None
        return _execute_tool(
            "conflict_list",
            _resolve_caller,
            lambda c: {
                "conflicts": [
                    _dump(cf)
                    for cf in container.sync.list_conflicts(c, project_id, status=st, limit=limit)
                ]
            },
            project_id=project_id,
        )

    @mcp.tool()
    def conflict_resolve(
        conflict_id: str,
        resolution_note: str,
        status: str = "RESOLVED",
    ) -> dict[str, Any]:
        """Record an explicit audited resolution for a preserved conflict."""
        return _execute_tool(
            "conflict_resolve",
            _resolve_caller,
            lambda c: _dump(
                container.sync.resolve_conflict(
                    c,
                    conflict_id,
                    resolution_note=resolution_note,
                    status=ConflictStatus(status),
                )
            ),
        )

    # ------------------------------------------------------------------
    # Stable Resources (minimal, not duplicating every tool)
    # ------------------------------------------------------------------

    @mcp.resource("ecb://projects")
    def resource_projects() -> str:
        """Accessible ECB project catalog as JSON."""
        caller = _resolve_caller()
        items = [_dump(p) for p in container.projects.list_projects(caller)]
        return json.dumps({"projects": items}, indent=2)

    @mcp.resource("ecb://project/{project_id}/summary")
    def resource_project_summary(project_id: str) -> str:
        """Compact summary of a project's latest specs, decisions, and context count."""
        caller = _resolve_caller()
        proj = container.projects.get(caller, project_id)
        specs = container.specs.list_specs(caller, project_id)
        decs = container.decisions.list_decisions(caller, project_id)
        ctx = container.context.list_latest(caller, project_id, limit=50)
        return json.dumps(
            {
                "project": _dump(proj),
                "spec_count": len(specs),
                "decision_count": len(decs),
                "context_count": len(ctx),
                "spec_keys": sorted({s.key for s in specs}),
                "decision_keys": sorted({d.key for d in decs}),
            },
            indent=2,
        )

    return mcp
