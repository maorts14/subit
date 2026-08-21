"""Create the initial Subit schema."""

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("source_path", sa.Text(), nullable=False, unique=True),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("source_size", sa.BigInteger(), nullable=False),
        sa.Column("source_modified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.BigInteger(), nullable=False),
        sa.Column("container_format", sa.String(120), nullable=False),
        sa.Column("selected_audio_track_index", sa.Integer()),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("active_cue_set_id", sa.Uuid()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "audio_tracks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stream_index", sa.Integer(), nullable=False),
        sa.Column("codec_name", sa.String(80), nullable=False),
        sa.Column("language", sa.String(20)),
        sa.Column("title", sa.String(255)),
        sa.Column("channels", sa.Integer()),
        sa.Column("channel_layout", sa.String(80)),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("is_commentary", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("project_id", "stream_index"),
    )
    op.create_index("ix_audio_tracks_project_id", "audio_tracks", ["project_id"])
    op.create_table(
        "processing_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("stage", sa.String(30), nullable=False),
        sa.Column("progress", sa.Float(), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_processing_runs_project_id", "processing_runs", ["project_id"])
    op.create_index("ix_processing_runs_status", "processing_runs", ["status"])
    op.create_table(
        "processing_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id",
            sa.Uuid(),
            sa.ForeignKey("processing_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("start_ms", sa.BigInteger(), nullable=False),
        sa.Column("end_ms", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("transcript_path", sa.Text()),
        sa.Column("aligned_path", sa.Text()),
        sa.UniqueConstraint("run_id", "chunk_index"),
    )
    op.create_index("ix_processing_chunks_run_id", "processing_chunks", ["run_id"])
    op.create_table(
        "artifacts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id",
            sa.Uuid(),
            sa.ForeignKey("processing_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "kind"),
    )
    op.create_index("ix_artifacts_run_id", "artifacts", ["run_id"])
    op.create_table(
        "cue_sets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id",
            sa.Uuid(),
            sa.ForeignKey("processing_runs.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("revision_cursor", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "cues",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "cue_set_id",
            sa.Uuid(),
            sa.ForeignKey("cue_sets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("start_ms", sa.BigInteger(), nullable=False),
        sa.Column("end_ms", sa.BigInteger(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float()),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.UniqueConstraint("cue_set_id", "position"),
    )
    op.create_index("ix_cues_cue_set_id", "cues", ["cue_set_id"])
    op.create_table(
        "cue_revisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "cue_set_id",
            sa.Uuid(),
            sa.ForeignKey("cue_sets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(30), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("cue_set_id", "sequence"),
    )
    op.create_index("ix_cue_revisions_cue_set_id", "cue_revisions", ["cue_set_id"])


def downgrade() -> None:
    op.drop_table("cue_revisions")
    op.drop_table("cues")
    op.drop_table("cue_sets")
    op.drop_table("artifacts")
    op.drop_table("processing_chunks")
    op.drop_table("processing_runs")
    op.drop_table("audio_tracks")
    op.drop_table("projects")
