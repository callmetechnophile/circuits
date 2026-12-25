"""Unit tests for specification, decision, and handoff state machines."""

from __future__ import annotations

import pytest

from ecb.domain.enums import EntityType, HandoffStatus, RecordState
from ecb.domain.exceptions import ImmutableRecordError, InvalidTransitionError
from ecb.domain.state_machine import (
    validate_handoff_transition,
    validate_mutable_in_place,
    validate_record_transition,
)


@pytest.mark.parametrize(
    ("entity_type", "current", "target", "via_supersede"),
    [
        (EntityType.SPECIFICATION, RecordState.DRAFT, RecordState.PROPOSED, False),
        (EntityType.SPECIFICATION, RecordState.PROPOSED, RecordState.APPROVED, False),
        (EntityType.SPECIFICATION, RecordState.APPROVED, RecordState.FROZEN, False),
        (EntityType.SPECIFICATION, RecordState.FROZEN, RecordState.SUPERSEDED, True),
        (EntityType.DECISION, RecordState.DRAFT, RecordState.PROPOSED, False),
        (EntityType.DECISION, RecordState.PROPOSED, RecordState.APPROVED, False),
        (EntityType.DECISION, RecordState.APPROVED, RecordState.FROZEN, False),
        (EntityType.DECISION, RecordState.FROZEN, RecordState.SUPERSEDED, True),
        (EntityType.DECISION, RecordState.PROPOSED, RecordState.REJECTED, False),
    ],
)
def test_valid_transitions(
    entity_type: EntityType, current: RecordState, target: RecordState, via_supersede: bool
) -> None:
    validate_record_transition(entity_type, current, target, via_supersede=via_supersede)


@pytest.mark.parametrize(
    ("entity_type", "current", "target", "via_supersede"),
    [
        (EntityType.DECISION, RecordState.DRAFT, RecordState.FROZEN, False),
        (EntityType.DECISION, RecordState.FROZEN, RecordState.DRAFT, False),
        (EntityType.DECISION, RecordState.FROZEN, RecordState.SUPERSEDED, False),
        (EntityType.DECISION, RecordState.SUPERSEDED, RecordState.APPROVED, False),
        (EntityType.DECISION, RecordState.ARCHIVED, RecordState.DRAFT, False),
        (EntityType.SPECIFICATION, RecordState.DRAFT, RecordState.APPROVED, False),
        (EntityType.SPECIFICATION, RecordState.FROZEN, RecordState.SUPERSEDED, False),
        (EntityType.SPECIFICATION, RecordState.FROZEN, RecordState.FROZEN, False),
    ],
)
def test_invalid_transitions(
    entity_type: EntityType, current: RecordState, target: RecordState, via_supersede: bool
) -> None:
    with pytest.raises(InvalidTransitionError):
        validate_record_transition(entity_type, current, target, via_supersede=via_supersede)


@pytest.mark.parametrize(
    "state",
    [RecordState.FROZEN, RecordState.SUPERSEDED, RecordState.REJECTED, RecordState.ARCHIVED],
)
def test_immutable_states_reject_in_place_edit(state: RecordState) -> None:
    with pytest.raises(ImmutableRecordError):
        validate_mutable_in_place(EntityType.DECISION, state)


def test_handoff_transitions() -> None:
    validate_handoff_transition(HandoffStatus.OPEN, HandoffStatus.IN_PROGRESS)
    validate_handoff_transition(HandoffStatus.IN_PROGRESS, HandoffStatus.BLOCKED)
    validate_handoff_transition(HandoffStatus.BLOCKED, HandoffStatus.IN_PROGRESS)
    validate_handoff_transition(HandoffStatus.IN_PROGRESS, HandoffStatus.COMPLETED)
    with pytest.raises(InvalidTransitionError):
        validate_handoff_transition(HandoffStatus.COMPLETED, HandoffStatus.OPEN)
