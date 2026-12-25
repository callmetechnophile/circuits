"""Initial ECB V0.1 schema for SQLite and PostgreSQL.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-26 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("repo_url", sa.String(length=500), nullable=True),
        sa.Column("default_branch", sa.String(length=120), nullable=False, server_default="main"),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("schema_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_projects_slug", "projects", ["slug"], unique=True)

    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("local_path", sa.String(length=1000), nullable=False),
        sa.Column("repo_identity", sa.String(length=500), nullable=True),
        sa.Column("host_label", sa.String(length=120), nullable=False, server_default="local"),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("local_path", "host_label", name="uq_workspace_path_host"),
    )
    op.create_index("ix_workspaces_project_id", "workspaces", ["project_id"])
    op.create_index("ix_workspaces_repo_identity", "workspaces", ["repo_identity"])

    op.create_table(
        "specifications",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("lineage_id", sa.String(length=36), nullable=False),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("state", sa.String(length=30), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("supersedes_id", sa.String(length=36), nullable=True),
        sa.Column("superseded_by_id", sa.String(length=36), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("author_client_id", sa.String(length=120), nullable=False),
        sa.Column("origin", sa.String(length=60), nullable=False, server_default="local"),
        sa.Column("schema_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "lineage_id", "revision", name="uq_spec_lineage_rev"),
    )
    op.create_index("ix_specifications_project_id", "specifications", ["project_id"])
    op.create_index("ix_specifications_lineage_id", "specifications", ["lineage_id"])
    op.create_index("ix_specifications_state", "specifications", ["state"])
    op.create_index("ix_spec_project_key_rev", "specifications", ["project_id", "key", "revision"])

    op.create_table(
        "decisions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("lineage_id", sa.String(length=36), nullable=False),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("consequences", sa.Text(), nullable=False, server_default=""),
        sa.Column("state", sa.String(length=30), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("supersedes_id", sa.String(length=36), nullable=True),
        sa.Column("superseded_by_id", sa.String(length=36), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("author_client_id", sa.String(length=120), nullable=False),
        sa.Column("origin", sa.String(length=60), nullable=False, server_default="local"),
        sa.Column("schema_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "lineage_id", "revision", name="uq_decision_lineage_rev"),
    )
    op.create_index("ix_decisions_project_id", "decisions", ["project_id"])
    op.create_index("ix_decisions_lineage_id", "decisions", ["lineage_id"])
    op.create_index("ix_decisions_state", "decisions", ["state"])
    op.create_index("ix_decision_project_key_rev", "decisions", ["project_id", "key", "revision"])

    op.create_table(
        "context_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("lineage_id", sa.String(length=36), nullable=False),
        sa.Column("key", sa.String(length=160), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=60), nullable=False, server_default="note"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_latest", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("provenance_ref", sa.String(length=500), nullable=True),
        sa.Column("author_client_id", sa.String(length=120), nullable=False),
        sa.Column("origin", sa.String(length=60), nullable=False, server_default="local"),
        sa.Column("schema_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "lineage_id", "revision", name="uq_context_lineage_rev"),
    )
    op.create_index("ix_context_records_project_id", "context_records", ["project_id"])
    op.create_index("ix_context_records_lineage_id", "context_records", ["lineage_id"])
    op.create_index("ix_context_records_category", "context_records", ["category"])
    op.create_index("ix_context_records_is_latest", "context_records", ["is_latest"])
    op.create_index("ix_context_project_key_latest", "context_records", ["project_id", "key", "is_latest"])

    op.create_table(
        "handoffs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("target_client", sa.String(length=120), nullable=False, server_default="antigravity"),
        sa.Column("spec_ids", sa.JSON(), nullable=False),
        sa.Column("decision_ids", sa.JSON(), nullable=False),
        sa.Column("acceptance_criteria", sa.JSON(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("author_client_id", sa.String(length=120), nullable=False),
        sa.Column("origin", sa.String(length=60), nullable=False, server_default="local"),
        sa.Column("schema_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_handoffs_project_id", "handoffs", ["project_id"])
    op.create_index("ix_handoffs_status", "handoffs", ["status"])

    op.create_table(
        "implementation_reports",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("handoff_id", sa.String(length=36), sa.ForeignKey("handoffs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("commit_sha", sa.String(length=64), nullable=True),
        sa.Column("branch", sa.String(length=200), nullable=True),
        sa.Column("changed_files", sa.JSON(), nullable=False),
        sa.Column("verification_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("known_limitations", sa.JSON(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("author_client_id", sa.String(length=120), nullable=False),
        sa.Column("origin", sa.String(length=60), nullable=False, server_default="local"),
        sa.Column("schema_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_implementation_reports_project_id", "implementation_reports", ["project_id"])
    op.create_index("ix_implementation_reports_commit_sha", "implementation_reports", ["commit_sha"])

    op.create_table(
        "test_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("report_id", sa.String(length=36), sa.ForeignKey("implementation_reports.id", ondelete="SET NULL"), nullable=True),
        sa.Column("suite_name", sa.String(length=200), nullable=False),
        sa.Column("command", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("passed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Float(), nullable=False, server_default="0"),
        sa.Column("commit_sha", sa.String(length=64), nullable=True),
        sa.Column("output_excerpt", sa.Text(), nullable=False, server_default=""),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("author_client_id", sa.String(length=120), nullable=False),
        sa.Column("origin", sa.String(length=60), nullable=False, server_default="local"),
        sa.Column("schema_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_test_runs_project_id", "test_runs", ["project_id"])
    op.create_index("ix_test_runs_status", "test_runs", ["status"])

    op.create_table(
        "experiments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("methodology", sa.Text(), nullable=False, server_default=""),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.Column("evidence_kind", sa.String(length=30), nullable=False, server_default="simulated"),
        sa.Column("commit_sha", sa.String(length=64), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("author_client_id", sa.String(length=120), nullable=False),
        sa.Column("origin", sa.String(length=60), nullable=False, server_default="local"),
        sa.Column("schema_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_experiments_project_id", "experiments", ["project_id"])

    op.create_table(
        "sync_events",
        sa.Column("event_id", sa.String(length=36), primary_key=True),
        sa.Column("schema_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("origin_client_id", sa.String(length=120), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=False),
        sa.Column("operation", sa.String(length=30), nullable=False),
        sa.Column("entity_revision", sa.Integer(), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sync_events_project_id", "sync_events", ["project_id"])
    op.create_index("ix_sync_events_status", "sync_events", ["status"])
    op.create_index("ix_sync_events_created_at", "sync_events", ["created_at"])
    op.create_index("ix_sync_events_status_retry", "sync_events", ["status", "next_retry_at"])

    op.create_table(
        "sync_inbox",
        sa.Column("event_id", sa.String(length=36), primary_key=True),
        sa.Column("schema_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("origin_client_id", sa.String(length=120), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=False),
        sa.Column("operation", sa.String(length=30), nullable=False),
        sa.Column("entity_revision", sa.Integer(), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sync_inbox_project_id", "sync_inbox", ["project_id"])

    op.create_table(
        "sync_conflicts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=160), nullable=False),
        sa.Column("local_event_id", sa.String(length=36), nullable=True),
        sa.Column("local_revision", sa.Integer(), nullable=True),
        sa.Column("remote_revision", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("local_payload", sa.JSON(), nullable=False),
        sa.Column("remote_payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="OPEN"),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("resolved_by_client_id", sa.String(length=120), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sync_conflicts_project_id", "sync_conflicts", ["project_id"])
    op.create_index("ix_sync_conflicts_status", "sync_conflicts", ["status"])

    op.create_table(
        "audit_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column("actor_client_id", sa.String(length=120), nullable=False),
        sa.Column("origin", sa.String(length=60), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=160), nullable=False),
        sa.Column("operation", sa.String(length=30), nullable=False),
        sa.Column("entity_revision", sa.Integer(), nullable=True),
        sa.Column("provenance", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_events_project_id", "audit_events", ["project_id"])
    op.create_index("ix_audit_events_actor_client_id", "audit_events", ["actor_client_id"])
    op.create_index("ix_audit_events_entity_type", "audit_events", ["entity_type"])
    op.create_index("ix_audit_events_entity_id", "audit_events", ["entity_id"])
    op.create_index("ix_audit_events_operation", "audit_events", ["operation"])
    op.create_index("ix_audit_events_created_at", "audit_events", ["created_at"])

    op.create_table(
        "client_credentials",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("client_id", sa.String(length=120), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("key_prefix", sa.String(length=20), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_client_credentials_client_id", "client_credentials", ["client_id"], unique=True)
    op.create_index("ix_client_credentials_key_hash", "client_credentials", ["key_hash"], unique=True)
    op.create_index("ix_client_credentials_is_revoked", "client_credentials", ["is_revoked"])

    op.create_table(
        "project_memberships",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("client_id", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=30), nullable=False, server_default="agent"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "client_id", name="uq_membership_project_client"),
    )
    op.create_index("ix_project_memberships_project_id", "project_memberships", ["project_id"])
    op.create_index("ix_project_memberships_client_id", "project_memberships", ["client_id"])


def downgrade() -> None:
    op.drop_table("project_memberships")
    op.drop_table("client_credentials")
    op.drop_table("audit_events")
    op.drop_table("sync_conflicts")
    op.drop_table("sync_inbox")
    op.drop_table("sync_events")
    op.drop_table("experiments")
    op.drop_table("test_runs")
    op.drop_table("implementation_reports")
    op.drop_table("handoffs")
    op.drop_table("context_records")
    op.drop_table("decisions")
    op.drop_table("specifications")
    op.drop_table("workspaces")
    op.drop_table("projects")
