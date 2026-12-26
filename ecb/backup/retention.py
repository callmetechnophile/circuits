"""Configurable retention policy that never deletes the sole verified backup."""

from __future__ import annotations

from dataclasses import dataclass

from ecb.backup.manifest import BackupManifest


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """Retention rules preserving recent backups plus periodic daily/weekly recovery points."""

    keep_last_n: int = 7
    keep_daily: int = 7
    keep_weekly: int = 4


def select_backups_to_delete(
    manifests: list[BackupManifest],
    policy: RetentionPolicy,
) -> list[BackupManifest]:
    """Return expired backups safe to delete while ALWAYS retaining >=1 verified backup."""
    if not manifests:
        return []
    ordered = sorted(manifests, key=lambda m: m.created_at_utc, reverse=True)
    verified = [m for m in ordered if m.verified]
    if len(verified) <= 1:
        # Never delete the only verified recovery point (or any backup when none is verified).
        return []

    keep_ids: set[str] = set()

    # Keep the newest N verified backups.
    for m in verified[: max(1, policy.keep_last_n)]:
        keep_ids.add(m.backup_id)

    # Keep newest verified backup per calendar day (UTC).
    seen_days: set[str] = set()
    for m in verified:
        day_key = m.created_at_utc.strftime("%Y-%m-%d")
        if day_key not in seen_days and len(seen_days) < max(0, policy.keep_daily):
            seen_days.add(day_key)
            keep_ids.add(m.backup_id)

    # Keep newest verified backup per ISO week (UTC).
    seen_weeks: set[str] = set()
    for m in verified:
        iso = m.created_at_utc.isocalendar()
        week_key = f"{iso.year}-W{iso.week:02d}"
        if week_key not in seen_weeks and len(seen_weeks) < max(0, policy.keep_weekly):
            seen_weeks.add(week_key)
            keep_ids.add(m.backup_id)

    # Never delete unverified staging backups automatically here; only expired verified ones.
    return [m for m in verified if m.backup_id not in keep_ids]
