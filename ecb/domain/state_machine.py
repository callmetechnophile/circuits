"""Deterministic state-transition validation for specifications, decisions, and handoffs."""

from __future__ import annotations

from ecb.domain.enums import EntityType, HandoffStatus, RecordState
from ecb.domain.exceptions import ImmutableRecordError, InvalidTransitionError

# Immutable states: content MUST NOT be modified in place.
IMMUTABLE_RECORD_STATES: frozenset[RecordState] = frozenset(
    {RecordState.FROZEN, RecordState.SUPERSEDED, RecordState.REJECTED, RecordState.ARCHIVED}
)

SPEC_TRANSITIONS: dict[RecordState, frozenset[RecordState]] = {
    RecordState.DRAFT: frozenset(
        {RecordState.PROPOSED, RecordState.REJECTED, RecordState.ARCHIVED}
    ),
    RecordState.PROPOSED: frozenset(
        {RecordState.DRAFT, RecordState.APPROVED, RecordState.REJECTED, RecordState.ARCHIVED}
    ),
    RecordState.APPROVED: frozenset(
        {RecordState.FROZEN, RecordState.SUPERSEDED, RecordState.ARCHIVED}
    ),
    # FROZEN -> SUPERSEDED is permitted ONLY via explicit supersede() operation.
    RecordState.FROZEN: frozenset({RecordState.SUPERSEDED, RecordState.ARCHIVED}),
    RecordState.SUPERSEDED: frozenset({RecordState.ARCHIVED}),
    RecordState.REJECTED: frozenset({RecordState.ARCHIVED}),
    RecordState.ARCHIVED: frozenset(),
}

DECISION_TRANSITIONS: dict[RecordState, frozenset[RecordState]] = {
    RecordState.DRAFT: frozenset(
        {RecordState.PROPOSED, RecordState.REJECTED, RecordState.ARCHIVED}
    ),
    RecordState.PROPOSED: frozenset(
        {RecordState.DRAFT, RecordState.APPROVED, RecordState.REJECTED, RecordState.ARCHIVED}
    ),
    RecordState.APPROVED: frozenset(
        {RecordState.FROZEN, RecordState.SUPERSEDED, RecordState.ARCHIVED}
    ),
    # FROZEN -> SUPERSEDED is permitted ONLY via explicit supersede() operation.
    RecordState.FROZEN: frozenset({RecordState.SUPERSEDED}),
    RecordState.SUPERSEDED: frozenset(),
    RecordState.REJECTED: frozenset({RecordState.ARCHIVED}),
    RecordState.ARCHIVED: frozenset(),
}

HANDOFF_TRANSITIONS: dict[HandoffStatus, frozenset[HandoffStatus]] = {
    HandoffStatus.OPEN: frozenset(
        {
            HandoffStatus.IN_PROGRESS,
            HandoffStatus.BLOCKED,
            HandoffStatus.COMPLETED,
            HandoffStatus.CANCELLED,
        }
    ),
    HandoffStatus.IN_PROGRESS: frozenset(
        {
            HandoffStatus.BLOCKED,
            HandoffStatus.COMPLETED,
            HandoffStatus.CANCELLED,
            HandoffStatus.OPEN,
        }
    ),
    HandoffStatus.BLOCKED: frozenset(
        {HandoffStatus.IN_PROGRESS, HandoffStatus.OPEN, HandoffStatus.CANCELLED}
    ),
    HandoffStatus.COMPLETED: frozenset(),
    HandoffStatus.CANCELLED: frozenset(),
}


def validate_mutable_in_place(entity_type: EntityType, state: RecordState) -> None:
    """Raise ImmutableRecordError if a record's content cannot be edited in place."""
    if state in IMMUTABLE_RECORD_STATES:
        raise ImmutableRecordError(
            f"{entity_type.value} in state '{state.value}' is immutable and cannot be modified "
            "in place; create a new revision via supersede instead."
        )


def validate_record_transition(
    entity_type: EntityType,
    current: RecordState,
    target: RecordState,
    *,
    via_supersede: bool = False,
) -> None:
    """Validate a lifecycle transition for a specification or decision."""
    if current == target:
        raise InvalidTransitionError(f"{entity_type.value} is already in state '{current.value}'.")
    if target == RecordState.SUPERSEDED and not via_supersede:
        raise InvalidTransitionError(
            f"{entity_type.value} can only transition to SUPERSEDED through the explicit "
            "supersede operation."
        )
    if entity_type == EntityType.SPECIFICATION:
        allowed = SPEC_TRANSITIONS.get(current, frozenset())
    elif entity_type == EntityType.DECISION:
        allowed = DECISION_TRANSITIONS.get(current, frozenset())
    else:
        raise InvalidTransitionError(f"Unsupported stateful entity type: {entity_type.value}")

    if target not in allowed:
        raise InvalidTransitionError(
            f"Invalid {entity_type.value} transition: '{current.value}' -> '{target.value}'."
        )


def validate_handoff_transition(current: HandoffStatus, target: HandoffStatus) -> None:
    """Validate a handoff status transition."""
    if current == target:
        return
    allowed = HANDOFF_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidTransitionError(
            f"Invalid handoff transition: '{current.value}' -> '{target.value}'."
        )
