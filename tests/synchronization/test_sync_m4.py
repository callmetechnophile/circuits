"""Dual-database synchronization and fault-injection tests for Milestone M4."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from contracts.schemas import EventEnvelope
from ecb.config import Settings
from ecb.domain.enums import ConflictStatus, EntityType, OperationType, RecordState, SyncStatus
from ecb.domain.models import (
    ContextRecordCreate,
    DecisionCreate,
    DecisionTransition,
    ImplementationReportDTO,
    ProjectCreate,
    new_uuid,
    utc_now,
)
from ecb.events import compute_payload_hash
from ecb.security.context import CallerContext
from ecb.services.container import build_container
from ecb.synchronization.engine import (
    CloudInboxProcessor,
    IngestOutcome,
    IngestResult,
    InProcessCloudTransport,
    LocalSyncWorker,
    event_to_envelope,
)


class _FlakyTransport:
    """Fault-injection transport failing a configurable number of times."""

    def __init__(self, inner: InProcessCloudTransport, *, fail_times: int = 0) -> None:
        self._inner = inner
        self._remaining_failures = fail_times
        self.delivered_calls = 0

    def deliver(self, envelope: EventEnvelope) -> IngestResult:
        self.delivered_calls += 1
        if self._remaining_failures > 0:
            self._remaining_failures -= 1
            raise ConnectionError("Simulated cloud disconnect")
        return self._inner.deliver(envelope)


def _dual_urls(tmp_path: Path) -> tuple[str, str]:
    local_url = f"sqlite:///{(tmp_path / 'local_node.db').as_posix()}"
    cloud_url = f"sqlite:///{(tmp_path / 'cloud_node.db').as_posix()}"
    return local_url, cloud_url


def test_offline_write_restart_reconnect_and_idempotent_duplicate(
    tmp_path: Path, admin_caller: CallerContext
) -> None:
    local_url, cloud_url = _dual_urls(tmp_path)
    local1 = build_container(Settings(database_url=local_url, node_mode="local"))
    cloud = build_container(Settings(database_url=cloud_url, node_mode="cloud"))
    try:
        # Step 1: Write offline while cloud is unreachable
        proj = local1.projects.register(
            admin_caller, ProjectCreate(slug="hybrid-proj", name="Hybrid Project")
        )
        ctx = local1.context.publish(
            admin_caller,
            ContextRecordCreate(
                project_id=proj.id,
                key="offline/note",
                title="Offline Note",
                content="Written while cloud was disconnected.",
            ),
        )
        dec = local1.decisions.create(
            admin_caller,
            DecisionCreate(
                project_id=proj.id,
                key="ADR-SYNC",
                title="Durable Offline Queue",
                rationale="Must survive restarts",
            ),
        )
        # Attempt sync against disconnected transport -> events enter RETRYING (not dropped)
        offline_transport = _FlakyTransport(
            InProcessCloudTransport(cloud.sync.inbox, admin_caller), fail_times=999
        )
        s_fail = local1.sync.trigger(admin_caller, offline_transport, ignore_backoff=True)
        assert s_fail.attempted == 3
        assert s_fail.retried == 3
        assert s_fail.acknowledged == 0
        st = local1.sync.status(admin_caller, project_id=proj.id)
        assert st["counts"][SyncStatus.RETRYING.value] == 3
        assert len(st["failures"]) == 3
    finally:
        local1.close()

    # Step 2: Simulate local process restart and reconnect
    local2 = build_container(Settings(database_url=local_url, node_mode="local"))
    try:
        real_transport = InProcessCloudTransport(cloud.sync.inbox, admin_caller)
        s_ok = local2.sync.trigger(admin_caller, real_transport, ignore_backoff=True)
        assert s_ok.acknowledged == 3
        assert s_ok.retried == 0

        # Verify data arrived on cloud node
        assert cloud.projects.get(admin_caller, proj.id).slug == "hybrid-proj"
        assert cloud.context.get(admin_caller, ctx.id).content == (
            "Written while cloud was disconnected."
        )
        assert cloud.decisions.get(admin_caller, dec.id).key == "ADR-SYNC"

        # Step 3: Duplicate delivery has ZERO side effects
        with local2.uow() as uow:
            all_events = uow.sync_events.list_by_project(proj.id, limit=20)
        dup_result = cloud.sync.inbox.ingest(admin_caller, event_to_envelope(all_events[0]))
        assert dup_result.outcome == IngestOutcome.DUPLICATE
    finally:
        local2.close()
        cloud.close()


def test_bounded_backoff_and_dead_letter(tmp_path: Path, admin_caller: CallerContext) -> None:
    local_url, cloud_url = _dual_urls(tmp_path)
    local = build_container(Settings(database_url=local_url, node_mode="local"))
    cloud = build_container(Settings(database_url=cloud_url, node_mode="cloud"))
    try:
        proj = local.projects.register(admin_caller, ProjectCreate(slug="dlq", name="DLQ Test"))
        worker = LocalSyncWorker(local.uow, max_retries=3, base_backoff_s=10.0, max_backoff_s=30.0)
        flaky = _FlakyTransport(
            InProcessCloudTransport(cloud.sync.inbox, admin_caller), fail_times=10
        )

        t0 = utc_now()
        r1 = worker.run_once(flaky, project_id=proj.id, now=t0)
        assert r1.retried == 1
        # Calling again immediately respects backoff (0 attempts)
        r_skip = worker.run_once(flaky, project_id=proj.id, now=t0 + timedelta(seconds=2))
        assert r_skip.attempted == 0
        # After backoff expires -> retry 2
        r2 = worker.run_once(flaky, project_id=proj.id, now=t0 + timedelta(seconds=15))
        assert r2.retried == 1
        # Third failure hits max_retries -> DEAD_LETTER
        r3 = worker.run_once(flaky, project_id=proj.id, now=t0 + timedelta(seconds=60))
        assert r3.dead_lettered == 1

        st = local.sync.status(admin_caller, project_id=proj.id)
        assert st["counts"][SyncStatus.DEAD_LETTER.value] == 1
        assert "Simulated cloud disconnect" in (st["failures"][0]["last_error"] or "")
    finally:
        local.close()
        cloud.close()


def test_frozen_decision_never_overwritten_conflict_preserved_and_resolved(
    tmp_path: Path, admin_caller: CallerContext
) -> None:
    local_url, cloud_url = _dual_urls(tmp_path)
    local = build_container(Settings(database_url=local_url, node_mode="local"))
    cloud = build_container(Settings(database_url=cloud_url, node_mode="cloud"))
    try:
        proj = cloud.projects.register(
            admin_caller, ProjectCreate(slug="gov-sync", name="Gov Sync")
        )
        d = cloud.decisions.create(
            admin_caller,
            DecisionCreate(
                project_id=proj.id,
                key="ADR-LOCKED",
                title="Original Frozen Title",
                rationale="Authoritative rationale",
            ),
        )
        d = cloud.decisions.transition(
            admin_caller,
            d.id,
            DecisionTransition(expected_revision=1, target_state=RecordState.PROPOSED),
        )
        d = cloud.decisions.transition(
            admin_caller,
            d.id,
            DecisionTransition(expected_revision=2, target_state=RecordState.APPROVED),
        )
        d = cloud.decisions.transition(
            admin_caller,
            d.id,
            DecisionTransition(expected_revision=3, target_state=RecordState.FROZEN),
        )

        # Malicious/stale remote event tries to overwrite the frozen decision in place
        tampered = d.model_copy(
            update={"title": "TAMPERED", "rationale": "Overwritten!", "revision": 5}
        ).model_dump(mode="json")
        env = EventEnvelope(
            event_id=new_uuid(),
            project_id=proj.id,
            origin_client_id="rogue-local",
            entity_type=EntityType.DECISION,
            entity_id=d.id,
            operation=OperationType.UPDATE,
            entity_revision=5,
            created_at=utc_now(),
            payload_hash=compute_payload_hash(tampered),
            payload=tampered,
        )
        res = cloud.sync.inbox.ingest(admin_caller, env)
        assert res.outcome == IngestOutcome.CONFLICT
        assert res.conflict_id is not None

        # Cloud frozen decision MUST remain untouched
        reloaded = cloud.decisions.get(admin_caller, d.id)
        assert reloaded.state == RecordState.FROZEN
        assert reloaded.title == "Original Frozen Title"
        assert reloaded.rationale == "Authoritative rationale"

        # Conflict is inspectable and resolvable with audit trail
        conflicts = cloud.sync.list_conflicts(admin_caller, proj.id, status=ConflictStatus.OPEN)
        assert len(conflicts) == 1
        resolved = cloud.sync.resolve_conflict(
            admin_caller,
            conflicts[0].id,
            resolution_note="Rejected stale overwrite; kept frozen v4.",
        )
        assert resolved.status == ConflictStatus.RESOLVED
        audit = cloud.audit.query(admin_caller, project_id=proj.id, operation=OperationType.RESOLVE)
        assert len(audit) == 1
    finally:
        local.close()
        cloud.close()


def test_tampered_payload_hash_and_append_only_coexistence(
    tmp_path: Path, admin_caller: CallerContext
) -> None:
    _, cloud_url = _dual_urls(tmp_path)
    cloud = build_container(Settings(database_url=cloud_url, node_mode="cloud"))
    try:
        proj = cloud.projects.register(admin_caller, ProjectCreate(slug="ao-sync", name="AO Sync"))
        # Tampered hash rejected
        bad_payload = {"id": new_uuid(), "title": "Tampered"}
        bad_env = EventEnvelope(
            event_id=new_uuid(),
            project_id=proj.id,
            origin_client_id="client-x",
            entity_type=EntityType.IMPLEMENTATION_REPORT,
            entity_id=bad_payload["id"],
            operation=OperationType.CREATE,
            entity_revision=1,
            created_at=utc_now(),
            payload_hash="0" * 64,
            payload=bad_payload,
        )
        assert cloud.sync.inbox.ingest(admin_caller, bad_env).outcome == IngestOutcome.REJECTED

        # Two append-only reports coexist cleanly
        inbox: CloudInboxProcessor = cloud.sync.inbox
        for idx in (1, 2):
            rep = ImplementationReportDTO(
                id=new_uuid(),
                project_id=proj.id,
                handoff_id=None,
                title=f"Report {idx}",
                summary=f"Summary {idx}",
                commit_sha=f"{idx}" * 7,
                branch="main",
                changed_files=[],
                verification_summary="ok",
                known_limitations=[],
                metadata={},
                revision=1,
                author_client_id="agent-a",
                origin="local",
                schema_version="1.0",
                created_at=utc_now(),
            ).model_dump(mode="json")
            env = EventEnvelope(
                event_id=new_uuid(),
                project_id=proj.id,
                origin_client_id="agent-a",
                entity_type=EntityType.IMPLEMENTATION_REPORT,
                entity_id=rep["id"],
                operation=OperationType.CREATE,
                entity_revision=1,
                created_at=utc_now(),
                payload_hash=compute_payload_hash(rep),
                payload=rep,
            )
            assert inbox.ingest(admin_caller, env).outcome == IngestOutcome.ACKNOWLEDGED

        with cloud.uow() as uow:
            assert len(uow.reports.list_by_project(proj.id)) == 2
    finally:
        cloud.close()
