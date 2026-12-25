"""Versioned backup manifest contract for ECB local SurrealDB backups."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class BackupManifest(BaseModel):
    """Metadata and integrity manifest stored alongside every encrypted ECB backup."""

    model_config = ConfigDict(extra="forbid")

    backup_id: str = Field(min_length=1)
    created_at_utc: datetime
    surrealdb_version: str = Field(min_length=1)
    ecb_version: str = Field(min_length=1)
    schema_version: str = Field(default="1.0")
    export_filename: str = Field(min_length=1)
    encrypted_filename: str = Field(min_length=1)
    sha256_checksum: str = Field(min_length=64, max_length=64)
    sha256_encrypted: str = Field(min_length=64, max_length=64)
    export_size_bytes: int = Field(ge=0)
    encrypted_size_bytes: int = Field(ge=0)
    backup_format: str = Field(min_length=1)
    table_counts: dict[str, int] = Field(default_factory=dict)
    verified: bool = False
