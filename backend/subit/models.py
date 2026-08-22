import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source_path: Mapped[str] = mapped_column(Text, unique=True)
    display_name: Mapped[str] = mapped_column(String(255))
    source_size: Mapped[int] = mapped_column(BigInteger)
    source_modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int] = mapped_column(BigInteger)
    container_format: Mapped[str] = mapped_column(String(120))
    selected_audio_track_index: Mapped[int | None] = mapped_column(Integer)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    active_cue_set_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    audio_tracks: Mapped[list["AudioTrack"]] = relationship(
        cascade="all, delete-orphan", back_populates="project"
    )
    runs: Mapped[list["ProcessingRun"]] = relationship(
        cascade="all, delete-orphan", back_populates="project"
    )
    translation_runs: Mapped[list["TranslationRun"]] = relationship(
        cascade="all, delete-orphan", back_populates="project"
    )


class AudioTrack(Base):
    __tablename__ = "audio_tracks"
    __table_args__ = (UniqueConstraint("project_id", "stream_index"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    stream_index: Mapped[int] = mapped_column(Integer)
    codec_name: Mapped[str] = mapped_column(String(80))
    language: Mapped[str | None] = mapped_column(String(20))
    title: Mapped[str | None] = mapped_column(String(255))
    channels: Mapped[int | None] = mapped_column(Integer)
    channel_layout: Mapped[str | None] = mapped_column(String(80))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    is_commentary: Mapped[bool] = mapped_column(Boolean, default=False)

    project: Mapped[Project] = relationship(back_populates="audio_tracks")


class ProcessingRun(Base):
    __tablename__ = "processing_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    stage: Mapped[str] = mapped_column(String(30), default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    config: Mapped[dict] = mapped_column(JSON)
    config_hash: Mapped[str] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text, default="Waiting to start")
    error_message: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    project: Mapped[Project] = relationship(back_populates="runs")
    chunks: Mapped[list["ProcessingChunk"]] = relationship(
        cascade="all, delete-orphan", back_populates="run"
    )
    artifacts: Mapped[list["Artifact"]] = relationship(
        cascade="all, delete-orphan", back_populates="run"
    )
    cue_set: Mapped["CueSet | None"] = relationship(
        cascade="all, delete-orphan", back_populates="run", uselist=False
    )


class ProcessingChunk(Base):
    __tablename__ = "processing_chunks"
    __table_args__ = (UniqueConstraint("run_id", "chunk_index"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="CASCADE"), index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[int] = mapped_column(BigInteger)
    end_ms: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    transcript_path: Mapped[str | None] = mapped_column(Text)
    aligned_path: Mapped[str | None] = mapped_column(Text)

    run: Mapped[ProcessingRun] = relationship(back_populates="chunks")


class Artifact(Base):
    __tablename__ = "artifacts"
    __table_args__ = (UniqueConstraint("run_id", "kind"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(40))
    path: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    run: Mapped[ProcessingRun] = relationship(back_populates="artifacts")


class CueSet(Base):
    __tablename__ = "cue_sets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="CASCADE"), unique=True
    )
    language: Mapped[str] = mapped_column(String(20), default="en")
    source_cue_set_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cue_sets.id", ondelete="SET NULL"), index=True
    )
    source_revision: Mapped[int | None] = mapped_column(Integer)
    revision_cursor: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    run: Mapped[ProcessingRun | None] = relationship(back_populates="cue_set")
    cues: Mapped[list["Cue"]] = relationship(cascade="all, delete-orphan", back_populates="cue_set")
    revisions: Mapped[list["CueRevision"]] = relationship(
        cascade="all, delete-orphan", back_populates="cue_set"
    )


class Cue(Base):
    __tablename__ = "cues"
    __table_args__ = (UniqueConstraint("cue_set_id", "position"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    cue_set_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cue_sets.id", ondelete="CASCADE"), index=True
    )
    source_cue_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cues.id", ondelete="SET NULL"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[int] = mapped_column(BigInteger)
    end_ms: Mapped[int] = mapped_column(BigInteger)
    text: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)

    cue_set: Mapped[CueSet] = relationship(back_populates="cues")


class CueRevision(Base):
    __tablename__ = "cue_revisions"
    __table_args__ = (UniqueConstraint("cue_set_id", "sequence"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    cue_set_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cue_sets.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    operation: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    cue_set: Mapped[CueSet] = relationship(back_populates="revisions")


class TranslationRun(Base):
    __tablename__ = "translation_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    source_cue_set_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cue_sets.id", ondelete="CASCADE"), index=True
    )
    source_revision: Mapped[int] = mapped_column(Integer)
    output_cue_set_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cue_sets.id", ondelete="SET NULL"), unique=True
    )
    target_language: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(80))
    model: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    stage: Mapped[str] = mapped_column(String(30), default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    config: Mapped[dict] = mapped_column(JSON)
    config_hash: Mapped[str] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text, default="Waiting to translate")
    error_message: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    total_cues: Mapped[int] = mapped_column(Integer)
    failed_cues: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    project: Mapped[Project] = relationship(back_populates="translation_runs")
    source_cue_set: Mapped[CueSet] = relationship(foreign_keys=[source_cue_set_id])
    output_cue_set: Mapped[CueSet | None] = relationship(foreign_keys=[output_cue_set_id])
    batches: Mapped[list["TranslationBatch"]] = relationship(
        cascade="all, delete-orphan", back_populates="run"
    )


class TranslationBatch(Base):
    __tablename__ = "translation_batches"
    __table_args__ = (UniqueConstraint("run_id", "batch_index"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("translation_runs.id", ondelete="CASCADE"), index=True
    )
    batch_index: Mapped[int] = mapped_column(Integer)
    start_position: Mapped[int] = mapped_column(Integer)
    end_position: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    failed_cues: Mapped[int] = mapped_column(Integer, default=0)
    input_payload: Mapped[dict] = mapped_column(JSON)
    output_payload: Mapped[dict | None] = mapped_column(JSON)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    run: Mapped[TranslationRun] = relationship(back_populates="batches")
