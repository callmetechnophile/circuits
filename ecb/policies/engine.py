"""Deterministic policy evaluation for every mutation category and client identity."""

from __future__ import annotations

from dataclasses import dataclass

from ecb.domain.enums import EntityType, OperationType, RecordState, Role
from ecb.domain.exceptions import ImmutableRecordError, PolicyDeniedError
from ecb.security.context import CallerContext

# Autonomous record categories agents may create/append without human approval.
_AGENT_AUTONOMOUS_ENTITIES = frozenset(
    {
        EntityType.CONTEXT_RECORD,
        EntityType.HANDOFF,
        EntityType.IMPLEMENTATION_REPORT,
        EntityType.TEST_RUN,
        EntityType.EXPERIMENT,
        EntityType.ARCHITECTURE_REVIEW,
    }
)

# States that require MAINTAINER or ADMIN authority on specifications and decisions.
_GOVERNED_TARGET_STATES = frozenset(
    {RecordState.APPROVED, RecordState.FROZEN, RecordState.ARCHIVED}
)


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    allowed: bool
    reason: str
    rule_id: str


def evaluate_policy(
    caller: CallerContext,
    *,
    entity_type: EntityType,
    operation: OperationType,
    project_id: str | None = None,
    target_state: RecordState | None = None,
    current_state: RecordState | None = None,
) -> PolicyDecision:
    """Evaluate a mutation deterministically. Never delegates decisions to an LLM."""
    if project_id is not None and not caller.can_access_project(project_id):
        return PolicyDecision(
            allowed=False,
            reason=f"Client '{caller.client_id}' is not authorized for project '{project_id}'.",
            rule_id="PROJECT_ISOLATION",
        )

    # Admin-only credential governance.
    if entity_type == EntityType.CLIENT_CREDENTIAL and not caller.is_admin:
        return PolicyDecision(
            allowed=False,
            reason="Only admin callers may create or revoke client credentials.",
            rule_id="CREDENTIAL_ADMIN_ONLY",
        )

    # Nobody can mutate content of an immutable record in place.
    if (
        entity_type in (EntityType.SPECIFICATION, EntityType.DECISION)
        and operation == OperationType.UPDATE
        and current_state
        in (RecordState.FROZEN, RecordState.SUPERSEDED, RecordState.REJECTED, RecordState.ARCHIVED)
    ):
        return PolicyDecision(
            allowed=False,
            reason=f"Cannot modify immutable {entity_type.value} in state '{current_state.value}'.",
            rule_id="IMMUTABLE_RECORD",
        )

    if caller.is_admin:
        return PolicyDecision(
            allowed=True, reason="Admin authority granted.", rule_id="ADMIN_ALLOW"
        )

    effective_roles = caller.roles
    if not effective_roles or effective_roles == frozenset({Role.READER}):
        return PolicyDecision(
            allowed=False,
            reason="Read-only clients are not permitted to perform mutations.",
            rule_id="READER_DENY_WRITE",
        )

    if Role.MAINTAINER in effective_roles or Role.ADMIN in effective_roles:
        return PolicyDecision(
            allowed=True,
            reason="Maintainer authority granted for project-scoped operation.",
            rule_id="MAINTAINER_ALLOW",
        )

    # AGENT autonomous policy boundary
    if Role.AGENT in effective_roles:
        if entity_type in _AGENT_AUTONOMOUS_ENTITIES:
            return PolicyDecision(
                allowed=True,
                reason=f"Autonomous agent write allowed for '{entity_type.value}'.",
                rule_id="AGENT_AUTONOMOUS_ALLOW",
            )
        if entity_type in (EntityType.SPECIFICATION, EntityType.DECISION):
            if operation == OperationType.CREATE and target_state in (
                None,
                RecordState.DRAFT,
                RecordState.PROPOSED,
            ):
                return PolicyDecision(
                    allowed=True,
                    reason="Agents may create DRAFT or PROPOSED specifications/decisions.",
                    rule_id="AGENT_PROPOSE_ALLOW",
                )
            if operation == OperationType.TRANSITION and target_state in (
                RecordState.DRAFT,
                RecordState.PROPOSED,
            ):
                return PolicyDecision(
                    allowed=True,
                    reason="Agents may transition records between DRAFT and PROPOSED.",
                    rule_id="AGENT_PROPOSE_TRANSITION_ALLOW",
                )
            if target_state in _GOVERNED_TARGET_STATES or operation == OperationType.SUPERSEDE:
                return PolicyDecision(
                    allowed=False,
                    reason="Agents cannot approve, freeze, archive, or supersede governed records.",
                    rule_id="AGENT_GOVERNED_DENY",
                )
        if entity_type in (EntityType.PROJECT, EntityType.WORKSPACE):
            return PolicyDecision(
                allowed=True,
                reason="Agent allowed to register/update scoped workspace or project metadata.",
                rule_id="AGENT_PROJECT_ALLOW",
            )

    return PolicyDecision(
        allowed=False,
        reason=f"Policy denies '{operation.value}' on '{entity_type.value}' for caller "
        f"'{caller.client_id}'.",
        rule_id="DEFAULT_DENY",
    )


def enforce_policy(
    caller: CallerContext,
    *,
    entity_type: EntityType,
    operation: OperationType,
    project_id: str | None = None,
    target_state: RecordState | None = None,
    current_state: RecordState | None = None,
) -> PolicyDecision:
    """Enforce policy decision, raising PolicyDeniedError on denial."""
    decision = evaluate_policy(
        caller,
        entity_type=entity_type,
        operation=operation,
        project_id=project_id,
        target_state=target_state,
        current_state=current_state,
    )
    if not decision.allowed:
        if decision.rule_id == "IMMUTABLE_RECORD":
            raise ImmutableRecordError(f"[{decision.rule_id}] {decision.reason}")
        raise PolicyDeniedError(f"[{decision.rule_id}] {decision.reason}")
    return decision
