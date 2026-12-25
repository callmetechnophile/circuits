"""Decision service enforcing immutable frozen history and explicit supersession."""

from __future__ import annotations

from collections.abc import Callable

from ecb.domain.enums import EntityType, OperationType, RecordState, Role
from ecb.domain.exceptions import AuthorizationError, ConflictError, NotFoundError
from ecb.domain.models import (
    SCHEMA_VERSION,
    DecisionCreate,
    DecisionDTO,
    DecisionSupersede,
    DecisionTransition,
    DecisionUpdate,
    new_uuid,
    utc_now,
)
from ecb.domain.state_machine import validate_mutable_in_place, validate_record_transition
from ecb.policies.engine import enforce_policy
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext
from ecb.services._common import record_mutation


class DecisionService:
    """Manages architectural/engineering decisions with immutable frozen records."""

    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def create(self, caller: CallerContext, payload: DecisionCreate) -> DecisionDTO:
        caller.require_project_access(payload.project_id)
        if Role.READER in caller.roles and not caller.is_admin and len(caller.roles) == 1:
            raise AuthorizationError("Read-only clients cannot create decisions.")
        enforce_policy(
            caller,
            entity_type=EntityType.DECISION,
            operation=OperationType.CREATE,
            project_id=payload.project_id,
            target_state=payload.state,
        )
        if payload.state not in (RecordState.DRAFT, RecordState.PROPOSED):
            raise AuthorizationError(
                f"Decisions must start in DRAFT or PROPOSED state, not '{payload.state.value}'."
            )

        now = utc_now()
        with self._uow_factory() as uow:
            if uow.projects.get_by_id(payload.project_id) is None:
                raise NotFoundError(f"Project '{payload.project_id}' not found.")
            if uow.decisions.get_latest_by_key(payload.project_id, payload.key) is not None:
                raise ConflictError(
                    f"Decision key '{payload.key}' already exists in project "
                    f"'{payload.project_id}'; use supersede to create a new revision."
                )
            dto = DecisionDTO(
                id=new_uuid(),
                project_id=payload.project_id,
                lineage_id=new_uuid(),
                key=payload.key,
                title=payload.title,
                rationale=payload.rationale,
                consequences=payload.consequences,
                state=payload.state,
                revision=1,
                supersedes_id=None,
                superseded_by_id=None,
                tags=list(payload.tags),
                metadata=dict(payload.metadata),
                author_client_id=caller.client_id,
                origin=caller.origin,
                schema_version=SCHEMA_VERSION,
                created_at=now,
                updated_at=now,
            )
            saved = uow.decisions.create(dto)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.DECISION,
                entity_id=saved.id,
                operation=OperationType.CREATE,
                entity_revision=saved.revision,
                provenance={"key": saved.key, "state": saved.state.value},
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def get(self, caller: CallerContext, decision_id: str) -> DecisionDTO:
        with self._uow_factory() as uow:
            decision = uow.decisions.get_by_id(decision_id)
            if decision is None:
                raise NotFoundError(f"Decision '{decision_id}' not found.")
            caller.require_project_access(decision.project_id)
            return decision

    def get_by_key(self, caller: CallerContext, project_id: str, key: str) -> DecisionDTO:
        caller.require_project_access(project_id)
        with self._uow_factory() as uow:
            decision = uow.decisions.get_latest_by_key(project_id, key)
            if decision is None:
                raise NotFoundError(f"Decision '{key}' not found in project '{project_id}'.")
            return decision

    def list_decisions(
        self, caller: CallerContext, project_id: str, *, state: RecordState | None = None
    ) -> list[DecisionDTO]:
        caller.require_project_access(project_id)
        with self._uow_factory() as uow:
            return uow.decisions.list_by_project(project_id, state=state)

    def history(
        self, caller: CallerContext, project_id: str, key_or_lineage: str
    ) -> list[DecisionDTO]:
        caller.require_project_access(project_id)
        with self._uow_factory() as uow:
            latest = uow.decisions.get_latest_by_key(project_id, key_or_lineage)
            lineage_id = latest.lineage_id if latest is not None else key_or_lineage
            return uow.decisions.list_history(project_id, lineage_id)

    def update(
        self, caller: CallerContext, decision_id: str, payload: DecisionUpdate
    ) -> DecisionDTO:
        now = utc_now()
        with self._uow_factory() as uow:
            current = uow.decisions.get_by_id(decision_id)
            if current is None:
                raise NotFoundError(f"Decision '{decision_id}' not found.")
            caller.require_project_access(current.project_id)
            enforce_policy(
                caller,
                entity_type=EntityType.DECISION,
                operation=OperationType.UPDATE,
                project_id=current.project_id,
                current_state=current.state,
            )
            validate_mutable_in_place(EntityType.DECISION, current.state)
            if current.revision != payload.expected_revision:
                raise ConflictError(
                    f"Decision '{decision_id}' revision mismatch: "
                    f"current={current.revision}, expected={payload.expected_revision}."
                )
            updated_dto = current.model_copy(
                update={
                    "title": payload.title if payload.title is not None else current.title,
                    "rationale": (
                        payload.rationale if payload.rationale is not None else current.rationale
                    ),
                    "consequences": (
                        payload.consequences
                        if payload.consequences is not None
                        else current.consequences
                    ),
                    "tags": list(payload.tags) if payload.tags is not None else list(current.tags),
                    "metadata": (
                        dict(payload.metadata)
                        if payload.metadata is not None
                        else dict(current.metadata)
                    ),
                    "revision": current.revision + 1,
                    "updated_at": now,
                }
            )
            saved = uow.decisions.update_in_place(updated_dto, payload.expected_revision)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.DECISION,
                entity_id=saved.id,
                operation=OperationType.UPDATE,
                entity_revision=saved.revision,
                provenance={"previous_revision": current.revision},
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def transition(
        self, caller: CallerContext, decision_id: str, payload: DecisionTransition
    ) -> DecisionDTO:
        now = utc_now()
        with self._uow_factory() as uow:
            current = uow.decisions.get_by_id(decision_id)
            if current is None:
                raise NotFoundError(f"Decision '{decision_id}' not found.")
            caller.require_project_access(current.project_id)
            enforce_policy(
                caller,
                entity_type=EntityType.DECISION,
                operation=OperationType.TRANSITION,
                project_id=current.project_id,
                current_state=current.state,
                target_state=payload.target_state,
            )
            validate_record_transition(
                EntityType.DECISION, current.state, payload.target_state, via_supersede=False
            )
            if current.revision != payload.expected_revision:
                raise ConflictError(
                    f"Decision '{decision_id}' revision mismatch: "
                    f"current={current.revision}, expected={payload.expected_revision}."
                )
            updated_dto = current.model_copy(
                update={
                    "state": payload.target_state,
                    "revision": current.revision + 1,
                    "updated_at": now,
                }
            )
            saved = uow.decisions.update_in_place(updated_dto, payload.expected_revision)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.DECISION,
                entity_id=saved.id,
                operation=OperationType.TRANSITION,
                entity_revision=saved.revision,
                provenance={
                    "from_state": current.state.value,
                    "to_state": saved.state.value,
                    "reason": payload.reason,
                },
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def supersede(
        self, caller: CallerContext, decision_id: str, payload: DecisionSupersede
    ) -> DecisionDTO:
        now = utc_now()
        with self._uow_factory() as uow:
            prior = uow.decisions.get_by_id(decision_id)
            if prior is None:
                raise NotFoundError(f"Decision '{decision_id}' not found.")
            caller.require_project_access(prior.project_id)
            enforce_policy(
                caller,
                entity_type=EntityType.DECISION,
                operation=OperationType.SUPERSEDE,
                project_id=prior.project_id,
                current_state=prior.state,
                target_state=payload.new_state,
            )
            validate_record_transition(
                EntityType.DECISION, prior.state, RecordState.SUPERSEDED, via_supersede=True
            )
            new_id = new_uuid()
            new_dto = DecisionDTO(
                id=new_id,
                project_id=prior.project_id,
                lineage_id=prior.lineage_id,
                key=prior.key,
                title=payload.title,
                rationale=payload.rationale,
                consequences=payload.consequences,
                state=payload.new_state,
                revision=prior.revision + 1,
                supersedes_id=prior.id,
                superseded_by_id=None,
                tags=list(payload.tags) if payload.tags is not None else list(prior.tags),
                metadata=(
                    dict(payload.metadata) if payload.metadata is not None else dict(prior.metadata)
                ),
                author_client_id=caller.client_id,
                origin=caller.origin,
                schema_version=SCHEMA_VERSION,
                created_at=now,
                updated_at=now,
            )
            uow.decisions.mark_superseded(prior.id, new_id, prior.revision, now)
            saved = uow.decisions.create(new_dto)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.DECISION,
                entity_id=saved.id,
                operation=OperationType.SUPERSEDE,
                entity_revision=saved.revision,
                provenance={
                    "supersedes_id": prior.id,
                    "prior_revision": prior.revision,
                    "prior_state": prior.state.value,
                    "reason": payload.reason,
                },
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved
