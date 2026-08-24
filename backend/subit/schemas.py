import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AudioTrackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    stream_index: int
    codec_name: str
    language: str | None
    title: str | None
    channels: int | None
    channel_layout: str | None
    is_default: bool
    is_commentary: bool


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    status: str
    stage: str
    progress: float
    config: dict
    message: str
    error_message: str | None
    cancel_requested: bool
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    cue_set_id: uuid.UUID | None = None
    cue_set_revision: int | None = None


class TranslationRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    source_cue_set_id: uuid.UUID
    source_revision: int
    output_cue_set_id: uuid.UUID | None
    target_language: str
    status: str
    stage: str
    progress: float
    message: str
    error_message: str | None
    cancel_requested: bool
    total_cues: int
    failed_cues: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class ProjectOut(BaseModel):
    id: uuid.UUID
    source_path: str
    display_name: str
    source_size: int
    source_modified_at: datetime
    duration_ms: int
    container_format: str
    selected_audio_track_index: int | None
    active_cue_set_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    audio_tracks: list[AudioTrackOut]
    latest_run: RunOut | None
    translation_runs: list[TranslationRunOut]


class ProjectCreate(BaseModel):
    source_path: str = Field(min_length=1)


class RunCreate(BaseModel):
    audio_track_index: int
    model: str | None = None
    device: str | None = None
    compute_type: str | None = None
    chunk_seconds: int | None = Field(default=None, ge=60, le=1800)
    max_line_length: int = Field(default=42, ge=20, le=80)
    max_cue_characters: int = Field(default=84, ge=40, le=160)
    min_duration_ms: int = Field(default=1000, ge=250, le=3000)
    max_duration_ms: int = Field(default=7000, ge=2000, le=12000)
    max_reading_speed: float = Field(default=20.0, ge=10, le=35)


class CueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cue_set_id: uuid.UUID
    source_cue_id: uuid.UUID | None
    position: int
    start_ms: int
    end_ms: int
    text: str
    confidence: float | None
    warnings: list[str]


class CueSetOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID | None
    language: str
    source_cue_set_id: uuid.UUID | None
    source_revision: int | None
    revision_cursor: int
    can_undo: bool
    can_redo: bool
    cues: list[CueOut]


class TranslationRunCreate(BaseModel):
    target_language: str = Field(default="he", pattern="^he$")


class CueUpdate(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str = Field(min_length=1)


class CueSplit(BaseModel):
    character_index: int | None = Field(default=None, ge=1)
    split_ms: int | None = Field(default=None, ge=0)


class DeleteProject(BaseModel):
    confirm_source_path: str


class SystemStatus(BaseModel):
    ffmpeg_ready: bool
    ffprobe_ready: bool
    gpu: str | None
    model_dir: str
