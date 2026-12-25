"""Coordination, evidence reporting, state aggregation, and architecture review service."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ecb.domain.enums import (
    ConflictStatus,
    EntityType,
    HandoffStatus,
    OperationType,
    RecordState,
    TestStatus,
)
from ecb.domain.exceptions import ConflictError, NotFoundError
from ecb.domain.models import (
    SCHEMA_VERSION,
    ExperimentCreate,
    ExperimentDTO,
    HandoffCreate,
    HandoffDTO,
    HandoffStatusUpdate,
    ImplementationReportCreate,
    ImplementationReportDTO,
    TestRunCreate,
    TestRunDTO,
    new_uuid,
    utc_now,
)
from ecb.domain.state_machine import validate_handoff_transition
from ecb.policies.engine import enforce_policy
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext
from ecb.services._common import record_mutation


class CoordinationService:
    """Manages handoffs, implementation reports, test runs, experiments, and reviews."""

    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    # ------------------------------------------------------------------
    # Handoffs
    # ------------------------------------------------------------------

    def create_handoff(self, caller: CallerContext, payload: HandoffCreate) -> HandoffDTO:
        enforce_policy(
            caller,
            entity_type=EntityType.HANDOFF,
            operation=OperationType.CREATE,
            project_id=payload.project_id,
        )
        now = utc_now()
        with self._uow_factory() as uow:
            if uow.projects.get_by_id(payload.project_id) is None:
                raise NotFoundError(f"Project '{payload.project_id}' not found.")
            dto = HandoffDTO(
                id=new_uuid(),
                project_id=payload.project_id,
                title=payload.title,
                summary=payload.summary,
                status=HandoffStatus.OPEN,
                target_client=payload.target_client,
                spec_ids=list(payload.spec_ids),
                decision_ids=list(payload.decision_ids),
                acceptance_criteria=list(payload.acceptance_criteria),
                metadata=dict(payload.metadata),
                revision=1,
                author_client_id=caller.client_id,
                origin=caller.origin,
                schema_version=SCHEMA_VERSION,
                created_at=now,
                updated_at=now,
            )
            saved = uow.handoffs.create(dto)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.HANDOFF,
                entity_id=saved.id,
                operation=OperationType.CREATE,
                entity_revision=saved.revision,
                provenance={"target_client": saved.target_client},
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def get_handoff(self, caller: CallerContext, handoff_id: str) -> HandoffDTO:
        with self._uow_factory() as uow:
            handoff = uow.handoffs.get_by_id(handoff_id)
            if handoff is None:
                raise NotFoundError(f"Handoff '{handoff_id}' not found.")
            caller.require_project_access(handoff.project_id)
            return handoff

    def update_handoff_status(
        self, caller: CallerContext, handoff_id: str, payload: HandoffStatusUpdate
    ) -> HandoffDTO:
        now = utc_now()
        with self._uow_factory() as uow:
            current = uow.handoffs.get_by_id(handoff_id)
            if current is None:
                raise NotFoundError(f"Handoff '{handoff_id}' not found.")
            enforce_policy(
                caller,
                entity_type=EntityType.HANDOFF,
                operation=OperationType.TRANSITION,
                project_id=current.project_id,
            )
            validate_handoff_transition(current.status, payload.status)
            if current.revision != payload.expected_revision:
                raise ConflictError(
                    f"Handoff '{handoff_id}' revision mismatch: "
                    f"current={current.revision}, expected={payload.expected_revision}."
                )
            new_meta = dict(current.metadata)
            if payload.note:
                notes = list(new_meta.get("status_notes", []))
                notes.append(
                    {
                        "at": now.isoformat(),
                        "by": caller.client_id,
                        "status": payload.status.value,
                        "note": payload.note,
                    }
                )
                new_meta["status_notes"] = notes
            updated = current.model_copy(
                update={
                    "status": payload.status,
                    "metadata": new_meta,
                    "revision": current.revision + 1,
                    "updated_at": now,
                }
            )
            saved = uow.handoffs.update(updated, payload.expected_revision)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.HANDOFF,
                entity_id=saved.id,
                operation=OperationType.TRANSITION,
                entity_revision=saved.revision,
                provenance={
                    "from_status": current.status.value,
                    "to_status": saved.status.value,
                    "note": payload.note,
                },
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    # ------------------------------------------------------------------
    # Implementation reports, test runs, experiments (append-only evidence)
    # ------------------------------------------------------------------

    def publish_report(
        self, caller: CallerContext, payload: ImplementationReportCreate
    ) -> ImplementationReportDTO:
        enforce_policy(
            caller,
            entity_type=EntityType.IMPLEMENTATION_REPORT,
            operation=OperationType.CREATE,
            project_id=payload.project_id,
        )
        now = utc_now()
        with self._uow_factory() as uow:
            if uow.projects.get_by_id(payload.project_id) is None:
                raise NotFoundError(f"Project '{payload.project_id}' not found.")
            dto = ImplementationReportDTO(
                id=new_uuid(),
                project_id=payload.project_id,
                handoff_id=payload.handoff_id,
                title=payload.title,
                summary=payload.summary,
                commit_sha=payload.commit_sha,
                branch=payload.branch,
                changed_files=list(payload.changed_files),
                verification_summary=payload.verification_summary,
                known_limitations=list(payload.known_limitations),
                metadata=dict(payload.metadata),
                revision=1,
                author_client_id=caller.client_id,
                origin=caller.origin,
                schema_version=SCHEMA_VERSION,
                created_at=now,
            )
            saved = uow.reports.create(dto)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.IMPLEMENTATION_REPORT,
                entity_id=saved.id,
                operation=OperationType.CREATE,
                entity_revision=1,
                provenance={"commit_sha": saved.commit_sha, "branch": saved.branch},
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def publish_test_run(self, caller: CallerContext, payload: TestRunCreate) -> TestRunDTO:
        enforce_policy(
            caller,
            entity_type=EntityType.TEST_RUN,
            operation=OperationType.CREATE,
            project_id=payload.project_id,
        )
        now = utc_now()
        with self._uow_factory() as uow:
            if uow.projects.get_by_id(payload.project_id) is None:
                raise NotFoundError(f"Project '{payload.project_id}' not found.")
            dto = TestRunDTO(
                id=new_uuid(),
                project_id=payload.project_id,
                report_id=payload.report_id,
                suite_name=payload.suite_name,
                command=payload.command,
                status=payload.status,
                passed_count=payload.passed_count,
                failed_count=payload.failed_count,
                skipped_count=payload.skipped_count,
                duration_ms=payload.duration_ms,
                commit_sha=payload.commit_sha,
                output_excerpt=payload.output_excerpt,
                metadata=dict(payload.metadata),
                author_client_id=caller.client_id,
                origin=caller.origin,
                schema_version=SCHEMA_VERSION,
                created_at=now,
            )
            saved = uow.test_runs.create(dto)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.TEST_RUN,
                entity_id=saved.id,
                operation=OperationType.CREATE,
                entity_revision=1,
                provenance={
                    "suite_name": saved.suite_name,
                    "status": saved.status.value,
                    "commit_sha": saved.commit_sha,
                },
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def publish_experiment(self, caller: CallerContext, payload: ExperimentCreate) -> ExperimentDTO:
        enforce_policy(
            caller,
            entity_type=EntityType.EXPERIMENT,
            operation=OperationType.CREATE,
            project_id=payload.project_id,
        )
        now = utc_now()
        with self._uow_factory() as uow:
            if uow.projects.get_by_id(payload.project_id) is None:
                raise NotFoundError(f"Project '{payload.project_id}' not found.")
            dto = ExperimentDTO(
                id=new_uuid(),
                project_id=payload.project_id,
                title=payload.title,
                hypothesis=payload.hypothesis,
                methodology=payload.methodology,
                parameters=dict(payload.parameters),
                results=dict(payload.results),
                evidence_kind=payload.evidence_kind,
                commit_sha=payload.commit_sha,
                metadata=dict(payload.metadata),
                author_client_id=caller.client_id,
                origin=caller.origin,
                schema_version=SCHEMA_VERSION,
                created_at=now,
            )
            saved = uow.experiments.create(dto)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.EXPERIMENT,
                entity_id=saved.id,
                operation=OperationType.CREATE,
                entity_revision=1,
                provenance={"evidence_kind": saved.evidence_kind, "commit_sha": saved.commit_sha},
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    # ------------------------------------------------------------------
    # Aggregation, commit provenance lookup & architecture review
    # ------------------------------------------------------------------

    def commit_lookup(
        self, caller: CallerContext, project_id: str, commit_sha: str
    ) -> dict[str, Any]:
        """Look up recorded ECB evidence linked to a Git commit SHA (no shell execution)."""
        caller.require_project_access(project_id)
        needle = commit_sha.strip().lower()
        with self._uow_factory() as uow:
            reports = [
                r.model_dump(mode="json")
                for r in uow.reports.list_by_project(project_id, limit=200)
                if r.commit_sha and r.commit_sha.lower().startswith(needle)
            ]
            tests = [
                t.model_dump(mode="json")
                for t in uow.test_runs.list_by_project(project_id, limit=200)
                if t.commit_sha and t.commit_sha.lower().startswith(needle)
            ]
            experiments = [
                e.model_dump(mode="json")
                for e in uow.experiments.list_by_project(project_id, limit=200)
                if e.commit_sha and e.commit_sha.lower().startswith(needle)
            ]
        return {
            "project_id": project_id,
            "commit_query": commit_sha,
            "reports": reports,
            "test_runs": tests,
            "experiments": experiments,
        }

    def project_state_summary(self, caller: CallerContext, project_id: str) -> dict[str, Any]:
        """Aggregate engineering state across specs, decisions, handoffs, reports, and tests."""
        caller.require_project_access(project_id)
        with self._uow_factory() as uow:
            proj = uow.projects.get_by_id(project_id)
            if proj is None:
                raise NotFoundError(f"Project '{project_id}' not found.")
            specs = uow.specifications.list_by_project(project_id)
            decisions = uow.decisions.list_by_project(project_id)
            handoffs = uow.handoffs.list_by_project(project_id)
            reports = uow.reports.list_by_project(project_id, limit=200)
            tests = uow.test_runs.list_by_project(project_id, limit=200)
            experiments = uow.experiments.list_by_project(project_id, limit=200)
            conflicts = uow.conflicts.list_by_project(project_id, status=ConflictStatus.OPEN)

        return {
            "project_id": project_id,
            "project_slug": proj.slug,
            "specs": {
                "total_revisions": len(specs),
                "approved_or_frozen": sum(
                    1 for s in specs if s.state in (RecordState.APPROVED, RecordState.FROZEN)
                ),
            },
            "decisions": {
                "total_revisions": len(decisions),
                "frozen": sum(1 for d in decisions if d.state == RecordState.FROZEN),
            },
            "handoffs": {
                "total": len(handoffs),
                "open": sum(1 for h in handoffs if h.status == HandoffStatus.OPEN),
                "in_progress": sum(1 for h in handoffs if h.status == HandoffStatus.IN_PROGRESS),
                "completed": sum(1 for h in handoffs if h.status == HandoffStatus.COMPLETED),
            },
            "reports": len(reports),
            "test_runs": {
                "total": len(tests),
                "passed": sum(1 for t in tests if t.status == TestStatus.PASSED),
                "failed": sum(1 for t in tests if t.status == TestStatus.FAILED),
            },
            "experiments": len(experiments),
            "open_conflicts": len(conflicts),
            "recent_commit_shas": sorted(
                {r.commit_sha for r in reports if r.commit_sha}
                | {t.commit_sha for t in tests if t.commit_sha}
            )[:10],
        }

    def architecture_review(self, caller: CallerContext, project_id: str) -> dict[str, Any]:
        """Deterministic evidence-vs-requirements check.

        All automated findings are explicitly labelled as suggestions, not verified facts.
        """
        enforce_policy(
            caller,
            entity_type=EntityType.ARCHITECTURE_REVIEW,
            operation=OperationType.CREATE,
            project_id=project_id,
        )
        findings: list[dict[str, str]] = []
        with self._uow_factory() as uow:
            specs = uow.specifications.list_by_project(project_id)
            decisions = uow.decisions.list_by_project(project_id)
            handoffs = uow.handoffs.list_by_project(project_id)
            reports = uow.reports.list_by_project(project_id, limit=200)
            tests = uow.test_runs.list_by_project(project_id, limit=200)
            conflicts = uow.conflicts.list_by_project(project_id, status=ConflictStatus.OPEN)

            spec_map = {s.id: s for s in specs}
            dec_map = {d.id: d for d in decisions}

            if conflicts:
                findings.append(
                    {
                        "severity": "HIGH",
                        "classification": "SUGGESTION (not verified fact)",
                        "message": (
                            f"{len(conflicts)} open sync/revision conflict(s) require review."
                        ),
                    }
                )
            if any(t.status == TestStatus.FAILED for t in tests):
                findings.append(
                    {
                        "severity": "HIGH",
                        "classification": "SUGGESTION (not verified fact)",
                        "message": "One or more recorded test runs have FAILED status.",
                    }
                )
            for h in handoffs:
                if h.status == HandoffStatus.COMPLETED and not any(
                    r.handoff_id == h.id for r in reports
                ):
                    findings.append(
                        {
                            "severity": "MEDIUM",
                            "classification": "SUGGESTION (not verified fact)",
                            "message": f"Completed handoff '{h.title}' has no linked "
                            "implementation report.",
                        }
                    )
                for sid in h.spec_ids:
                    if sid in spec_map and spec_map[sid].state == RecordState.SUPERSEDED:
                        findings.append(
                            {
                                "severity": "MEDIUM",
                                "classification": "SUGGESTION (not verified fact)",
                                "message": f"Handoff '{h.title}' references superseded spec "
                                f"'{spec_map[sid].key}'.",
                            }
                        )
                for did in h.decision_ids:
                    if did in dec_map and dec_map[did].state == RecordState.SUPERSEDED:
                        findings.append(
                            {
                                "severity": "MEDIUM",
                                "classification": "SUGGESTION (not verified fact)",
                                "message": f"Handoff '{h.title}' references superseded decision "
                                f"'{dec_map[did].key}'.",
                            }
                        )
            if reports and not tests:
                findings.append(
                    {
                        "severity": "LOW",
                        "classification": "SUGGESTION (not verified fact)",
                        "message": "Implementation reports exist without any recorded test runs.",
                    }
                )

            review_id = new_uuid()
            record_mutation(
                uow,
                caller,
                project_id=project_id,
                entity_type=EntityType.ARCHITECTURE_REVIEW,
                entity_id=review_id,
                operation=OperationType.CREATE,
                entity_revision=1,
                provenance={"finding_count": len(findings)},
                emit_outbox=False,
            )
            uow.commit()

        return {
            "review_id": review_id,
            "project_id": project_id,
            "generated_at": utc_now().isoformat(),
            "disclaimer": (
                "Automated findings are deterministic heuristic suggestions, not verified facts."
            ),
            "findings": findings,
        }
