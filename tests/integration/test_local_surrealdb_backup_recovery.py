"""End-to-end encrypted backup, checksum, interrupted-backup, & isolated restore tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from adapters.surrealdb.server import LocalSurrealManager, LocalSurrealServerSpec
from ecb.backup import (
    BackupService,
    LocalDirectoryBackupStorage,
    RetentionPolicy,
    generate_backup_key_b64,
    load_or_create_key,
)
from ecb.domain.enums import RecordState
from ecb.domain.models import (
    ContextRecordCreate,
    DecisionCreate,
    DecisionSupersede,
    DecisionTransition,
    ProjectCreate,
    SpecificationCreate,
)
from ecb.security.context import CallerContext
from ecb.services.container import ServiceContainer

pytestmark = [pytest.mark.surrealdb]


def test_encrypted_backup_isolated_restore_tamper_and_interrupted_upload(
    container: ServiceContainer, admin_caller: CallerContext, tmp_path: Path
) -> None:
    svc = container
    p = svc.projects.register(
        admin_caller, ProjectCreate(slug="bkp-proj", name="Backup Recovery Project")
    )
    svc.specs.create(
        admin_caller,
        SpecificationCreate(project_id=p.id, key="SPEC-B1", title="Spec", body="Durable backup"),
    )
    dec = svc.decisions.create(
        admin_caller,
        DecisionCreate(project_id=p.id, key="ADR-B1", title="DB Choice", rationale="Old"),
    )
    for rev, st in ((1, RecordState.PROPOSED), (2, RecordState.APPROVED), (3, RecordState.FROZEN)):
        dec = svc.decisions.transition(
            admin_caller, dec.id, DecisionTransition(expected_revision=rev, target_state=st)
        )
    svc.decisions.supersede(
        admin_caller,
        dec.id,
        DecisionSupersede(
            expected_revision=4,
            title="DB Choice v2",
            rationale="Local SurrealDB with encrypted Drive backup",
            reason="Offline-first recovery",
        ),
    )
    svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p.id,
            key="ops/backup",
            title="Recovery Drill",
            content="AES-256-GCM authenticated encrypted backup verification marker.",
        ),
    )

    spec = LocalSurrealServerSpec(
        url=svc.settings.surrealdb_url,
        namespace=svc.settings.surrealdb_namespace,
        database=svc.settings.surrealdb_database,
        username=svc.settings.surrealdb_username,
        password=svc.settings.surrealdb_password,
        container_name="ecb-surreal-local",
    )
    mgr = LocalSurrealManager(spec)
    key = load_or_create_key(key_b64=generate_backup_key_b64())
    storage = LocalDirectoryBackupStorage(tmp_path / "backups")
    bkp_svc = BackupService(
        svc.surreal_db,
        mgr,
        storage,
        key,
        retention=RetentionPolicy(keep_last_n=1, keep_daily=0, keep_weekly=0),
    )

    # 1. Create encrypted backup & verify plaintext export is NOT uploaded
    created = bkp_svc.create_backup()
    objs = {o.name for o in storage.list_objects()}
    assert created.manifest.encrypted_filename in objs
    assert f"{created.manifest.backup_id}.manifest.json" in objs
    assert created.manifest.export_filename not in objs

    # Ensure raw ciphertext does not leak plaintext strings
    enc_path = (tmp_path / "backups") / created.manifest.encrypted_filename
    assert b"bkp-proj" not in enc_path.read_bytes()

    # 2. Verify & restore into an ISOLATED temporary database
    restored = bkp_svc.verify_and_restore_to_temp(
        created.manifest.backup_id, search_probe_query="Recovery Drill"
    )
    assert restored.ok is True
    assert restored.mismatches == []
    assert restored.frozen_decisions_verified == 1  # superseded v1 preserved
    assert restored.audit_events_verified >= 6
    assert restored.bm25_search_verified is True

    # 3. Active database remained untouched
    assert svc.projects.get(admin_caller, p.id).slug == "bkp-proj"

    # 4. Retention preserves the only verified backup
    ret = bkp_svc.apply_retention(dry_run=False)
    assert ret["deleted"] == []
    assert created.manifest.backup_id in ret["retained"]

    # 5. Interrupted backup (upload failure on manifest) does not corrupt existing backup
    class _FailingUploadStorage(LocalDirectoryBackupStorage):
        def upload_file(self, local_path: Path, remote_name: str):
            if remote_name.endswith(".manifest.json"):
                raise OSError("Simulated network interruption during manifest upload")
            return super().upload_file(local_path, remote_name)

    failing_svc = BackupService(
        svc.surreal_db, mgr, _FailingUploadStorage(tmp_path / "backups"), key
    )
    with pytest.raises(OSError, match="Simulated network interruption"):
        failing_svc.create_backup()

    # Original known-good backup is still listed and restorable
    listed = bkp_svc.list_backups()
    assert len(listed) == 1
    assert listed[0][0].backup_id == created.manifest.backup_id

    # 6. Tampered encrypted archive fails SHA-256 verification before import
    raw_enc = bytearray(enc_path.read_bytes())
    raw_enc[-1] ^= 0xFF
    enc_path.write_bytes(bytes(raw_enc))
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        bkp_svc.verify_and_restore_to_temp(created.manifest.backup_id)
