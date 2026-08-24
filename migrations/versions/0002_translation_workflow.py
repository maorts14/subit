"""Add persisted subtitle translation workflows."""

import sqlalchemy as sa
from alembic import op

revision = "0002_translation_workflow"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("cue_sets", "run_id", existing_type=sa.Uuid(), nullable=True)
    op.add_column(
        "cue_sets",
        sa.Column("language", sa.String(20), nullable=False, server_default="en"),
    )
    op.add_column("cue_sets", sa.Column("source_cue_set_id", sa.Uuid()))
    op.add_column("cue_sets", sa.Column("source_revision", sa.Integer()))
    op.create_foreign_key(
        "fk_cue_sets_source_cue_set_id",
        "cue_sets",
        "cue_sets",
        ["source_cue_set_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_cue_sets_source_cue_set_id", "cue_sets", ["source_cue_set_id"])
    op.alter_column("cue_sets", "language", server_default=None)

    op.add_column("cues", sa.Column("source_cue_id", sa.Uuid()))
    op.create_foreign_key(
        "fk_cues_source_cue_id",
        "cues",
        "cues",
        ["source_cue_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_cues_source_cue_id", "cues", ["source_cue_id"])

    op.create_table(
        "translation_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_cue_set_id",
            sa.Uuid(),
            sa.ForeignKey("cue_sets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_revision", sa.Integer(), nullable=False),
        sa.Column(
            "output_cue_set_id",
            sa.Uuid(),
            sa.ForeignKey("cue_sets.id", ondelete="SET NULL"),
            unique=True,
        ),
        sa.Column("target_language", sa.String(20), nullable=False),
        sa.Column("provider", sa.String(80), nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("stage", sa.String(30), nullable=False),
        sa.Column("progress", sa.Float(), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("total_cues", sa.Integer(), nullable=False),
        sa.Column("failed_cues", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_translation_runs_project_id", "translation_runs", ["project_id"])
    op.create_index(
        "ix_translation_runs_source_cue_set_id", "translation_runs", ["source_cue_set_id"]
    )
    op.create_index("ix_translation_runs_status", "translation_runs", ["status"])

    op.create_table(
        "translation_batches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id",
            sa.Uuid(),
            sa.ForeignKey("translation_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("batch_index", sa.Integer(), nullable=False),
        sa.Column("start_position", sa.Integer(), nullable=False),
        sa.Column("end_position", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("failed_cues", sa.Integer(), nullable=False),
        sa.Column("input_payload", sa.JSON(), nullable=False),
        sa.Column("output_payload", sa.JSON()),
        sa.Column("error_message", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("run_id", "batch_index"),
    )
    op.create_index("ix_translation_batches_run_id", "translation_batches", ["run_id"])


def downgrade() -> None:
    op.drop_table("translation_batches")
    op.drop_table("translation_runs")
    op.drop_index("ix_cues_source_cue_id", table_name="cues")
    op.drop_constraint("fk_cues_source_cue_id", "cues", type_="foreignkey")
    op.drop_column("cues", "source_cue_id")
    op.drop_index("ix_cue_sets_source_cue_set_id", table_name="cue_sets")
    op.drop_constraint("fk_cue_sets_source_cue_set_id", "cue_sets", type_="foreignkey")
    op.execute(sa.text("DELETE FROM cue_sets WHERE run_id IS NULL"))
    op.drop_column("cue_sets", "source_revision")
    op.drop_column("cue_sets", "source_cue_set_id")
    op.drop_column("cue_sets", "language")
    op.alter_column("cue_sets", "run_id", existing_type=sa.Uuid(), nullable=False)
