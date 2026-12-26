"""FastAPI application factory for ECB HTTP API and mounted Streamable HTTP MCP endpoint."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from apps.api.connections_ui import (
    build_connections_router,
    build_local_approve_router,
    render_connections_ui,
)
from apps.mcp.server import create_mcp_server, current_caller_var
from ecb.config import Settings
from ecb.domain.enums import ConflictStatus, EntityType, OperationType, RecordState
from ecb.domain.exceptions import AuthorizationError, DomainError
from ecb.domain.models import (
    ContextRecordCreate,
    ContextRecordRevise,
    DecisionCreate,
    DecisionSupersede,
    DecisionTransition,
    DecisionUpdate,
    ExperimentCreate,
    HandoffCreate,
    HandoffStatusUpdate,
    ImplementationReportCreate,
    ProjectCreate,
    ProjectUpdate,
    SpecificationCreate,
    SpecificationSupersede,
    SpecificationTransition,
    SpecificationUpdate,
    TestRunCreate,
    WorkspaceCreate,
    new_uuid,
)
from ecb.logging import log_event
from ecb.security.context import CallerContext
from ecb.security.rate_limit import SlidingWindowRateLimiter
from ecb.services.container import ServiceContainer, build_container

_logger = logging.getLogger("ecb.api")
_PUBLIC_PATHS = frozenset(
    {
        "/health",
        "/ready",
        "/openapi.json",
        "/docs",
        "/redoc",
        "/connections",
        "/connections/approve",
    }
)


def _extract_header(headers: list[tuple[bytes, bytes]], name: bytes) -> str | None:
    target = name.lower()
    for k, v in headers:
        if k.lower() == target:
            return v.decode("latin-1").strip()
    return None


def _extract_api_key(headers: list[tuple[bytes, bytes]]) -> str | None:
    auth = _extract_header(headers, b"authorization")
    if auth and auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return _extract_header(headers, b"x-api-key")


class ECBAuthAndLoggingMiddleware:
    """Pure ASGI middleware enforcing API key auth and structured request logging.

    Works seamlessly with both FastAPI routes and mounted Streamable HTTP MCP streams.
    """

    def __init__(self, app: ASGIApp, container: ServiceContainer) -> None:
        self.app = app
        self.container = container
        self.rate_limiter = SlidingWindowRateLimiter(
            max_requests_per_minute=container.settings.rate_limit_per_minute
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        method: str = scope.get("method", "GET")
        headers: list[tuple[bytes, bytes]] = list(scope.get("headers", []))
        request_id = _extract_header(headers, b"x-request-id") or new_uuid()
        started = time.perf_counter()
        status_code = 500
        caller_id: str | None = None

        async def _send_with_request_id(message: Any) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                resp_headers = list(message.get("headers", []))
                resp_headers.append((b"x-request-id", request_id.encode("latin-1")))
                message["headers"] = resp_headers
            await send(message)

        async def _json_error(code: int, err_code: str, message: str) -> None:
            body = json.dumps(
                {"error": {"code": err_code, "message": message, "request_id": request_id}}
            ).encode("utf-8")
            await _send_with_request_id(
                {
                    "type": "http.response.start",
                    "status": code,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("latin-1")),
                    ],
                }
            )
            await _send_with_request_id({"type": "http.response.body", "body": body})

        # Enforce request body size limit via Content-Length header when supplied.
        max_bytes = self.container.settings.request_max_bytes
        content_length = _extract_header(headers, b"content-length")
        if content_length is not None:
            try:
                if int(content_length) > max_bytes:
                    await _json_error(
                        413,
                        "PAYLOAD_TOO_LARGE",
                        f"Request exceeds maximum allowed size of {max_bytes} bytes.",
                    )
                    return
            except ValueError:
                await _json_error(400, "INVALID_CONTENT_LENGTH", "Malformed Content-Length header.")
                return

        if path in _PUBLIC_PATHS:
            await self.app(scope, receive, _send_with_request_id)
            return

        # Enforce request body size limit even for chunked requests without Content-Length.
        bytes_received = 0
        body_too_large = False

        async def _bounded_receive() -> Any:
            nonlocal bytes_received, body_too_large
            message = await receive()
            if message.get("type") == "http.request":
                chunk = message.get("body", b"")
                bytes_received += len(chunk)
                if bytes_received > max_bytes:
                    body_too_large = True
                    raise DomainError(
                        f"Request exceeds maximum allowed size of {max_bytes} bytes.",
                        code="PAYLOAD_TOO_LARGE",
                    )
            return message

        token = None
        try:
            if self.container.settings.auth_enabled:
                api_key = _extract_api_key(headers)
                if not api_key:
                    await _json_error(401, "UNAUTHORIZED", "Missing Bearer token or X-API-Key.")
                    return
                caller = self.container.auth.authenticate_api_key(
                    api_key, origin="http", request_id=request_id
                )
            else:
                caller = self.container.auth.resolve_local_caller(
                    self.container.settings.local_client_id,
                    is_local_admin=True,
                    origin="http",
                    request_id=request_id,
                )
            caller_id = caller.client_id
            allowed, retry_after = self.rate_limiter.allow(caller_id)
            if not allowed:
                await _json_error(
                    429,
                    "RATE_LIMITED",
                    f"Rate limit exceeded. Retry after {retry_after} second(s).",
                )
                return
            scope.setdefault("state", {})["caller"] = caller
            scope["state"]["request_id"] = request_id
            token = current_caller_var.set(caller)
            await self.app(scope, _bounded_receive, _send_with_request_id)
        except DomainError as exc:
            http_status = 413 if body_too_large else exc.http_status
            await _json_error(http_status, exc.code, exc.message)
        finally:
            if token is not None:
                current_caller_var.reset(token)
            duration_ms = (time.perf_counter() - started) * 1000.0
            log_event(
                _logger,
                logging.INFO,
                f"http {method} {path} -> {status_code}",
                request_id=request_id,
                client_id=caller_id,
                operation=f"{method} {path}",
                result=str(status_code),
                duration_ms=duration_ms,
            )


def _get_caller(request: Request) -> CallerContext:
    caller = getattr(request.state, "caller", None)
    if caller is None:
        caller = current_caller_var.get()
    if caller is None:
        raise DomainError("Authenticated caller missing.", code="UNAUTHORIZED")
    return caller  # type: ignore[no-any-return]


def create_app(
    settings: Settings | None = None,
    *,
    container: ServiceContainer | None = None,
    mount_mcp: bool = True,
    allowed_hosts: list[str] | None = None,
    oauth_gateway_local_url: str | None = None,
    oauth_loopback_secret: str | None = None,
) -> FastAPI:
    """Create the FastAPI application with typed REST endpoints and optional /mcp mount."""
    cfg = settings or Settings()
    owns_container = container is None
    svc = container or build_container(cfg)

    mcp_server = create_mcp_server(svc, allowed_hosts=allowed_hosts) if mount_mcp else None
    mcp_http_app = mcp_server.streamable_http_app() if mcp_server is not None else None

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            if mcp_server is not None:
                async with mcp_server.session_manager.run():
                    yield
            else:
                yield
        finally:
            if owns_container:
                svc.close()

    app = FastAPI(
        title="CIRCUIT API — Connect Web Agents to Local IDEs",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.container = svc
    app.state.mcp_server = mcp_server

    @app.exception_handler(DomainError)
    async def _domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=exc.http_status,
            content={"error": {"code": exc.code, "message": exc.message, "request_id": req_id}},
        )

    @app.exception_handler(ValueError)
    async def _value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=422,
            content={
                "error": {"code": "VALIDATION_ERROR", "message": str(exc), "request_id": req_id}
            },
        )

    # Health & Readiness (unauthenticated)
    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "product": "circuit",
            "service": "ecb",
            "mode": "local-only",
            "database": "surrealdb",
        }

    @app.get("/connections", include_in_schema=False)
    def connections_page() -> Response:
        return render_connections_ui()

    @app.get("/ready")
    def ready(response: Response) -> dict[str, Any]:
        db_ok = svc.health_check()
        if not db_ok:
            response.status_code = 503
            return {"status": "not_ready", "database": "unavailable"}
        return {"status": "ready", "database": "ok", "backend": "surrealdb"}

    # REST v1 router
    router = APIRouter(prefix="/api/v1")

    @router.get("/projects")
    def list_projects(request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return {"projects": [p.model_dump(mode="json") for p in svc.projects.list_projects(caller)]}

    @router.post("/projects", status_code=201)
    def register_project(payload: ProjectCreate, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.projects.register(caller, payload).model_dump(mode="json")

    @router.get("/projects/{project_id}")
    def get_project(project_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.projects.get(caller, project_id).model_dump(mode="json")

    @router.patch("/projects/{project_id}")
    def update_project(project_id: str, payload: ProjectUpdate, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.projects.update(caller, project_id, payload).model_dump(mode="json")

    @router.get("/projects/{project_id}/workspaces")
    def list_workspaces(project_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        items = svc.projects.list_workspaces(caller, project_id)
        return {"workspaces": [w.model_dump(mode="json") for w in items]}

    @router.post("/projects/{project_id}/workspaces", status_code=201)
    def register_workspace(
        project_id: str, payload: WorkspaceCreate, request: Request
    ) -> dict[str, Any]:
        if payload.project_id != project_id:
            raise DomainError(
                "Path project_id does not match request body project_id.", code="VALIDATION_ERROR"
            )
        caller = _get_caller(request)
        return svc.workspaces.register(caller, payload).model_dump(mode="json")

    @router.post("/workspaces/resolve")
    def resolve_workspace(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        ws, proj = svc.workspaces.resolve(
            caller,
            local_path=payload.get("local_path"),
            repo_identity=payload.get("repo_identity"),
        )
        return {
            "workspace": ws.model_dump(mode="json"),
            "project": proj.model_dump(mode="json"),
        }

    @router.get("/projects/{project_id}/context")
    def list_context(
        project_id: str, request: Request, category: str | None = None, limit: int = 100
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        items = svc.context.list_latest(caller, project_id, category=category, limit=limit)
        return {"records": [r.model_dump(mode="json") for r in items]}

    @router.post("/projects/{project_id}/context", status_code=201)
    def publish_context(
        project_id: str, payload: ContextRecordCreate, request: Request
    ) -> dict[str, Any]:
        if payload.project_id != project_id:
            raise DomainError(
                "Path project_id does not match request body project_id.", code="VALIDATION_ERROR"
            )
        caller = _get_caller(request)
        return svc.context.publish(caller, payload).model_dump(mode="json")

    @router.get("/projects/{project_id}/context/search")
    def search_context(
        project_id: str,
        q: str,
        request: Request,
        category: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        items = svc.context.search(caller, project_id, q, category=category, limit=limit)
        return {"records": [r.model_dump(mode="json") for r in items]}

    @router.get("/projects/{project_id}/context/{key_or_lineage:path}/history")
    def context_history(project_id: str, key_or_lineage: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        items = svc.context.history(caller, project_id, key_or_lineage)
        return {"records": [r.model_dump(mode="json") for r in items]}

    @router.get("/context/{record_id}")
    def get_context(record_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.context.get(caller, record_id).model_dump(mode="json")

    @router.post("/context/{record_id}/revise", status_code=201)
    def revise_context(
        record_id: str, payload: ContextRecordRevise, request: Request
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.context.revise(caller, record_id, payload).model_dump(mode="json")

    @router.get("/projects/{project_id}/specs")
    def list_specs(
        project_id: str, request: Request, state: RecordState | None = None
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        items = svc.specs.list_specs(caller, project_id, state=state)
        return {"specifications": [s.model_dump(mode="json") for s in items]}

    @router.post("/projects/{project_id}/specs", status_code=201)
    def create_spec(
        project_id: str, payload: SpecificationCreate, request: Request
    ) -> dict[str, Any]:
        if payload.project_id != project_id:
            raise DomainError(
                "Path project_id does not match request body project_id.", code="VALIDATION_ERROR"
            )
        caller = _get_caller(request)
        return svc.specs.create(caller, payload).model_dump(mode="json")

    @router.get("/specs/{spec_id}")
    def get_spec(spec_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.specs.get(caller, spec_id).model_dump(mode="json")

    @router.patch("/specs/{spec_id}")
    def update_spec(spec_id: str, payload: SpecificationUpdate, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.specs.update(caller, spec_id, payload).model_dump(mode="json")

    @router.post("/specs/{spec_id}/transition")
    def transition_spec(
        spec_id: str, payload: SpecificationTransition, request: Request
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.specs.transition(caller, spec_id, payload).model_dump(mode="json")

    @router.post("/specs/{spec_id}/supersede", status_code=201)
    def supersede_spec(
        spec_id: str, payload: SpecificationSupersede, request: Request
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.specs.supersede(caller, spec_id, payload).model_dump(mode="json")

    @router.get("/projects/{project_id}/decisions")
    def list_decisions(
        project_id: str, request: Request, state: RecordState | None = None
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        items = svc.decisions.list_decisions(caller, project_id, state=state)
        return {"decisions": [d.model_dump(mode="json") for d in items]}

    @router.post("/projects/{project_id}/decisions", status_code=201)
    def create_decision(
        project_id: str, payload: DecisionCreate, request: Request
    ) -> dict[str, Any]:
        if payload.project_id != project_id:
            raise DomainError(
                "Path project_id does not match request body project_id.", code="VALIDATION_ERROR"
            )
        caller = _get_caller(request)
        return svc.decisions.create(caller, payload).model_dump(mode="json")

    @router.get("/decisions/{decision_id}")
    def get_decision(decision_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.decisions.get(caller, decision_id).model_dump(mode="json")

    @router.patch("/decisions/{decision_id}")
    def update_decision(
        decision_id: str, payload: DecisionUpdate, request: Request
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.decisions.update(caller, decision_id, payload).model_dump(mode="json")

    @router.post("/decisions/{decision_id}/transition")
    def transition_decision(
        decision_id: str, payload: DecisionTransition, request: Request
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.decisions.transition(caller, decision_id, payload).model_dump(mode="json")

    @router.post("/decisions/{decision_id}/supersede", status_code=201)
    def supersede_decision(
        decision_id: str, payload: DecisionSupersede, request: Request
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.decisions.supersede(caller, decision_id, payload).model_dump(mode="json")

    @router.get("/audit")
    def query_audit(
        request: Request,
        project_id: str | None = None,
        entity_type: EntityType | None = None,
        entity_id: str | None = None,
        actor_client_id: str | None = None,
        operation: OperationType | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        items = svc.audit.query(
            caller,
            project_id=project_id,
            entity_type=entity_type,
            entity_id=entity_id,
            actor_client_id=actor_client_id,
            operation=operation,
            limit=limit,
        )
        return {"events": [e.model_dump(mode="json") for e in items]}

    # Provenance status & conflict resolution (cloud sync retired)
    @router.get("/sync/status")
    def sync_status(request: Request, project_id: str | None = None) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.sync.status(caller, project_id=project_id)

    # Encrypted backup & isolated restore endpoints (admin only)
    def _make_backup_service() -> Any:
        from pathlib import Path

        from adapters.surrealdb.server import LocalSurrealManager, LocalSurrealServerSpec
        from ecb.backup import (
            BackupService,
            BackupStorageBackend,
            GDriveCliBackupStorage,
            LocalDirectoryBackupStorage,
            RetentionPolicy,
            load_or_create_key,
        )

        st = svc.settings
        spec = LocalSurrealServerSpec(
            url=st.surrealdb_url,
            namespace=st.surrealdb_namespace,
            database=st.surrealdb_database,
            username=st.surrealdb_username,
            password=st.surrealdb_password,
            container_name=st.surrealdb_container_name,
            volume_name=st.surrealdb_volume_name,
            data_dir=st.surrealdb_data_dir,
        )
        manager = svc.server_manager or LocalSurrealManager(spec)
        key = load_or_create_key(
            key_b64=st.backup_key_b64,
            key_file=Path(st.backup_key_file),
            create_if_missing=False,
        )
        storage: BackupStorageBackend
        if st.backup_backend == "gdrive":
            storage = GDriveCliBackupStorage(
                folder_name=st.backup_gdrive_folder,
                folder_id=st.backup_gdrive_folder_id or None,
            )
        else:
            storage = LocalDirectoryBackupStorage(Path(st.backup_local_dir))
        return BackupService(
            svc.surreal_db,
            manager,
            storage,
            key,
            retention=RetentionPolicy(
                keep_last_n=st.backup_keep_last_n,
                keep_daily=st.backup_keep_daily,
                keep_weekly=st.backup_keep_weekly,
            ),
        )

    @router.get("/backups")
    def list_backups(request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        if not caller.is_admin:
            raise AuthorizationError("Admin role required to list backups.")
        bkp = _make_backup_service()
        return {"backups": [m.model_dump(mode="json") for m, _ in bkp.list_backups()]}

    @router.post("/backups", status_code=201)
    def create_backup(request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        if not caller.is_admin:
            raise AuthorizationError("Admin role required to create backups.")
        bkp = _make_backup_service()
        res = bkp.create_backup()
        return dict(res.manifest.model_dump(mode="json"))

    @router.post("/backups/{backup_id}/verify-restore")
    def verify_restore(backup_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        if not caller.is_admin:
            raise AuthorizationError("Admin role required to verify restores.")
        bkp = _make_backup_service()
        ver = bkp.verify_and_restore_to_temp(backup_id)
        return {
            "backup_id": ver.backup_id,
            "temp_namespace": ver.temp_namespace,
            "temp_database": ver.temp_database,
            "ok": ver.ok,
            "table_counts": ver.table_counts,
            "mismatches": ver.mismatches,
            "frozen_decisions_verified": ver.frozen_decisions_verified,
            "audit_events_verified": ver.audit_events_verified,
            "bm25_search_verified": ver.bm25_search_verified,
        }

    @router.get("/conflicts")
    def list_conflicts(
        project_id: str,
        request: Request,
        status: ConflictStatus | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        items = svc.sync.list_conflicts(caller, project_id, status=status, limit=limit)
        return {"conflicts": [cf.model_dump(mode="json") for cf in items]}

    @router.post("/conflicts/{conflict_id}/resolve")
    def resolve_conflict(
        conflict_id: str, payload: dict[str, Any], request: Request
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        note = str(payload.get("resolution_note", "")).strip()
        if not note:
            raise DomainError("resolution_note is required.", code="VALIDATION_ERROR")
        status = ConflictStatus(payload.get("status", "RESOLVED"))
        saved = svc.sync.resolve_conflict(caller, conflict_id, resolution_note=note, status=status)
        return saved.model_dump(mode="json")

    # Coordination, evidence, intelligence, and admin revocation routes (M6)
    @router.post("/projects/{project_id}/handoffs", status_code=201)
    def create_handoff(project_id: str, payload: HandoffCreate, request: Request) -> dict[str, Any]:
        if payload.project_id != project_id:
            raise DomainError(
                "Path project_id does not match request body project_id.", code="VALIDATION_ERROR"
            )
        caller = _get_caller(request)
        return svc.coordination.create_handoff(caller, payload).model_dump(mode="json")

    @router.get("/handoffs/{handoff_id}")
    def get_handoff(handoff_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.coordination.get_handoff(caller, handoff_id).model_dump(mode="json")

    @router.post("/handoffs/{handoff_id}/status")
    def update_handoff_status(
        handoff_id: str, payload: HandoffStatusUpdate, request: Request
    ) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.coordination.update_handoff_status(caller, handoff_id, payload).model_dump(
            mode="json"
        )

    @router.post("/projects/{project_id}/reports", status_code=201)
    def publish_report(
        project_id: str, payload: ImplementationReportCreate, request: Request
    ) -> dict[str, Any]:
        if payload.project_id != project_id:
            raise DomainError(
                "Path project_id does not match request body project_id.", code="VALIDATION_ERROR"
            )
        caller = _get_caller(request)
        return svc.coordination.publish_report(caller, payload).model_dump(mode="json")

    @router.post("/projects/{project_id}/tests", status_code=201)
    def publish_test_run(
        project_id: str, payload: TestRunCreate, request: Request
    ) -> dict[str, Any]:
        if payload.project_id != project_id:
            raise DomainError(
                "Path project_id does not match request body project_id.", code="VALIDATION_ERROR"
            )
        caller = _get_caller(request)
        return svc.coordination.publish_test_run(caller, payload).model_dump(mode="json")

    @router.post("/projects/{project_id}/experiments", status_code=201)
    def publish_experiment(
        project_id: str, payload: ExperimentCreate, request: Request
    ) -> dict[str, Any]:
        if payload.project_id != project_id:
            raise DomainError(
                "Path project_id does not match request body project_id.", code="VALIDATION_ERROR"
            )
        caller = _get_caller(request)
        return svc.coordination.publish_experiment(caller, payload).model_dump(mode="json")

    @router.get("/projects/{project_id}/state")
    def project_state(project_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.coordination.project_state_summary(caller, project_id)

    @router.post("/projects/{project_id}/architecture-review")
    def architecture_review(project_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.coordination.architecture_review(caller, project_id)

    @router.get("/projects/{project_id}/intelligence/contradictions")
    def detect_contradictions(project_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.intelligence.detect_contradictions(caller, project_id)

    @router.get("/projects/{project_id}/intelligence/search")
    def ranked_search(project_id: str, q: str, request: Request, limit: int = 20) -> dict[str, Any]:
        caller = _get_caller(request)
        return {"results": svc.intelligence.ranked_search(caller, project_id, q, limit=limit)}

    @router.get("/projects/{project_id}/commits/{commit_sha}")
    def commit_lookup(project_id: str, commit_sha: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.coordination.commit_lookup(caller, project_id, commit_sha)

    @router.post("/admin/credentials/{client_id}/revoke")
    def revoke_credential(client_id: str, request: Request) -> dict[str, Any]:
        caller = _get_caller(request)
        return svc.auth.revoke_credential(caller, client_id).model_dump(mode="json")

    app.include_router(router)
    app.include_router(build_connections_router(_get_caller))
    app.include_router(
        build_local_approve_router(
            gateway_local_url=oauth_gateway_local_url or "http://127.0.0.1:8050",
            loopback_secret=oauth_loopback_secret,
        )
    )
    app.add_middleware(ECBAuthAndLoggingMiddleware, container=svc)

    # Mount Streamable HTTP MCP endpoint last so FastAPI routes take precedence.
    if mcp_http_app is not None:
        app.mount("/", mcp_http_app)

    return app
