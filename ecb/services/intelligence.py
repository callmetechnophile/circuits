"""Deterministic context ranking and contradiction detection (no LLM dependency)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any

from ecb.domain.enums import RecordState
from ecb.domain.models import ContextRecordDTO
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext


class IntelligenceService:
    """Provides deterministic ranked context retrieval and contradiction checks."""

    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def ranked_search(
        self,
        caller: CallerContext,
        project_id: str,
        query: str,
        *,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Rank context matches using deterministic lexical, key-match, and recency scores."""
        caller.require_project_access(project_id)
        terms = [t.lower() for t in query.split() if t.strip()]
        with self._uow_factory() as uow:
            hits = uow.context.search(project_id, query, limit=max(limit * 2, 40))

        def _score(rec: ContextRecordDTO) -> float:
            score = 1.0
            key_l = rec.key.lower()
            title_l = rec.title.lower()
            content_l = rec.content.lower()
            tags_l = " ".join(rec.tags).lower()
            for term in terms:
                if term == key_l or term in key_l:
                    score += 5.0
                if term in title_l:
                    score += 3.0
                if term in tags_l:
                    score += 2.0
                if term in content_l:
                    score += 1.0
            if rec.category in ("architecture", "spec", "decision"):
                score += 1.5
            score += min(rec.revision * 0.1, 1.0)
            return round(score, 3)

        ranked = sorted(hits, key=lambda r: (_score(r), r.created_at), reverse=True)[:limit]
        return [{"score": _score(r), "record": r.model_dump(mode="json")} for r in ranked]

    def detect_contradictions(self, caller: CallerContext, project_id: str) -> dict[str, Any]:
        """Flag multiple active APPROVED/FROZEN records sharing a key."""
        caller.require_project_access(project_id)
        active_states = {RecordState.APPROVED, RecordState.FROZEN}
        spec_by_key: dict[str, list[str]] = defaultdict(list)
        dec_by_key: dict[str, list[str]] = defaultdict(list)

        with self._uow_factory() as uow:
            for s in uow.specifications.list_by_project(project_id):
                if s.state in active_states:
                    spec_by_key[s.key].append(f"{s.id}@r{s.revision}({s.state.value})")
            for d in uow.decisions.list_by_project(project_id):
                if d.state in active_states:
                    dec_by_key[d.key].append(f"{d.id}@r{d.revision}({d.state.value})")

        contradictions: list[dict[str, Any]] = []
        for key, refs in spec_by_key.items():
            if len(refs) > 1:
                contradictions.append(
                    {
                        "entity_type": "specification",
                        "key": key,
                        "active_revisions": refs,
                        "reason": "Multiple active APPROVED/FROZEN revisions share the same key.",
                    }
                )
        for key, refs in dec_by_key.items():
            if len(refs) > 1:
                contradictions.append(
                    {
                        "entity_type": "decision",
                        "key": key,
                        "active_revisions": refs,
                        "reason": "Multiple active APPROVED/FROZEN decisions share the same key.",
                    }
                )

        return {
            "project_id": project_id,
            "disclaimer": "Deterministic structural contradiction scan, not semantic AI judgment.",
            "contradictions": contradictions,
        }
