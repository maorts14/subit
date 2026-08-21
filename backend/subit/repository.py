import hashlib
import json
import uuid
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from subit.config import Settings
from subit.media import ProbedMedia, preferred_track_index
from subit.models import (
    Artifact,
    AudioTrack,
    Cue,
    CueRevision,
    CueSet,
    ProcessingRun,
    Project,
)
from subit.schemas import AudioTrackOut, ProjectOut, RunCreate, RunOut

ACTIVE_RUN_STATUSES = {"queued", "running"}


def _run_out(run: ProcessingRun | None) -> RunOut | None:
    if run is None:
        return None
    payload = RunOut.model_validate(run)
    payload.cue_set_id = run.cue_set.id if run.cue_set else None
    return payload


def project_out(project: Project) -> ProjectOut:
    latest = max(project.runs, key=lambda run: run.created_at, default=None)
    return ProjectOut(
        id=project.id,
        source_path=project.source_path,
        display_name=project.display_name,
        source_size=project.source_size,
        source_modified_at=project.source_modified_at,
        duration_ms=project.duration_ms,
        container_format=project.container_format,
        selected_audio_track_index=project.selected_audio_track_index,
        active_cue_set_id=project.active_cue_set_id,
        created_at=project.created_at,
        updated_at=project.updated_at,
        audio_tracks=[AudioTrackOut.model_validate(track) for track in project.audio_tracks],
        latest_run=_run_out(latest),
    )


def list_projects(session: Session) -> list[ProjectOut]:
    projects = session.scalars(
        select(Project)
        .options(
            selectinload(Project.audio_tracks),
            selectinload(Project.runs).selectinload(ProcessingRun.cue_set),
        )
        .order_by(Project.updated_at.desc())
    ).all()
    return [project_out(project) for project in projects]


def get_project(session: Session, project_id: uuid.UUID) -> Project | None:
    return session.scalar(
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.audio_tracks),
            selectinload(Project.runs).selectinload(ProcessingRun.cue_set),
        )
    )


def upsert_project(session: Session, media: ProbedMedia) -> Project:
    project = session.scalar(select(Project).where(Project.source_path == str(media.path)))
    if project is None:
        project = Project(
            source_path=str(media.path),
            display_name=media.path.name,
            source_size=media.size,
            source_modified_at=media.modified_at,
            duration_ms=media.duration_ms,
            container_format=media.container_format,
            selected_audio_track_index=preferred_track_index(media.tracks),
            settings={},
        )
        session.add(project)
        session.flush()
    else:
        running = session.scalar(
            select(func.count())
            .select_from(ProcessingRun)
            .where(
                ProcessingRun.project_id == project.id,
                ProcessingRun.status.in_(ACTIVE_RUN_STATUSES),
            )
        )
        if running:
            raise ValueError("Stop the active processing run before refreshing this movie")
        project.display_name = media.path.name
        project.source_size = media.size
        project.source_modified_at = media.modified_at
        project.duration_ms = media.duration_ms
        project.container_format = media.container_format
        session.execute(delete(AudioTrack).where(AudioTrack.project_id == project.id))
        project.selected_audio_track_index = preferred_track_index(media.tracks)

    for track in media.tracks:
        session.add(
            AudioTrack(
                project_id=project.id,
                stream_index=track.stream_index,
                codec_name=track.codec_name,
                language=track.language,
                title=track.title,
                channels=track.channels,
                channel_layout=track.channel_layout,
                is_default=track.is_default,
                is_commentary=track.is_commentary,
            )
        )
    session.commit()
    return get_project(session, project.id)


def create_run(
    session: Session,
    project: Project,
    request: RunCreate,
    settings: Settings,
) -> ProcessingRun:
    if request.audio_track_index not in {track.stream_index for track in project.audio_tracks}:
        raise ValueError("Selected audio track does not exist")
    current = Path(project.source_path)
    if not current.is_file():
        raise ValueError("Source movie is unavailable")
    stat = current.stat()
    if stat.st_size != project.source_size or int(stat.st_mtime) != int(
        project.source_modified_at.timestamp()
    ):
        raise ValueError("Source movie changed. Refresh the project before starting a new run")

    config = {
        "audio_track_index": request.audio_track_index,
        "model": request.model or settings.model,
        "device": request.device or settings.device,
        "compute_type": request.compute_type or settings.compute_type,
        "chunk_seconds": request.chunk_seconds or settings.chunk_seconds,
        "max_line_length": request.max_line_length,
        "max_cue_characters": request.max_cue_characters,
        "min_duration_ms": request.min_duration_ms,
        "max_duration_ms": request.max_duration_ms,
        "max_reading_speed": request.max_reading_speed,
        "source_size": project.source_size,
        "source_modified_at": project.source_modified_at.isoformat(),
    }
    encoded = json.dumps(config, sort_keys=True, separators=(",", ":")).encode()
    run = ProcessingRun(
        project_id=project.id,
        config=config,
        config_hash=hashlib.sha256(encoded).hexdigest(),
        status="queued",
        stage="queued",
        message="Waiting for the local processor",
    )
    project.selected_audio_track_index = request.audio_track_index
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def cue_state(cue: Cue) -> dict:
    return {
        "id": str(cue.id),
        "start_ms": cue.start_ms,
        "end_ms": cue.end_ms,
        "text": cue.text,
        "confidence": cue.confidence,
        "warnings": cue.warnings,
    }


def _renumber_cues(session: Session, cue_set_id: uuid.UUID) -> None:
    cues = session.scalars(
        select(Cue).where(Cue.cue_set_id == cue_set_id).order_by(Cue.start_ms, Cue.end_ms, Cue.id)
    ).all()

    # Move every cue outside the current range before assigning final positions.
    # PostgreSQL and SQLite both enforce the unique position constraint per row,
    # so a direct swap can otherwise collide halfway through the flush.
    max_position = max((cue.position for cue in cues), default=0)
    for index, cue in enumerate(cues, start=1):
        cue.position = max_position + index
    session.flush()

    for index, cue in enumerate(cues, start=1):
        cue.position = index
    session.flush()


def _record_revision(
    session: Session,
    cue_set: CueSet,
    operation: str,
    before: dict[str, dict | None],
    after: dict[str, dict | None],
) -> None:
    session.execute(
        delete(CueRevision).where(
            CueRevision.cue_set_id == cue_set.id,
            CueRevision.sequence > cue_set.revision_cursor,
        )
    )
    cue_set.revision_cursor += 1
    session.add(
        CueRevision(
            cue_set_id=cue_set.id,
            sequence=cue_set.revision_cursor,
            operation=operation,
            payload={"before": before, "after": after},
        )
    )


def update_cue(session: Session, cue: Cue, start_ms: int, end_ms: int, text: str) -> Cue:
    if end_ms <= start_ms:
        raise ValueError("Cue end must be after its start")
    previous = session.scalar(
        select(Cue)
        .where(Cue.cue_set_id == cue.cue_set_id, Cue.position < cue.position)
        .order_by(Cue.position.desc())
        .limit(1)
    )
    following = session.scalar(
        select(Cue)
        .where(Cue.cue_set_id == cue.cue_set_id, Cue.position > cue.position)
        .order_by(Cue.position)
        .limit(1)
    )
    if previous and start_ms < previous.end_ms:
        raise ValueError("Cue overlaps the previous cue")
    if following and end_ms > following.start_ms:
        raise ValueError("Cue overlaps the next cue")

    before = cue_state(cue)
    cue.start_ms = start_ms
    cue.end_ms = end_ms
    cue.text = text
    cue.warnings = []
    after = cue_state(cue)
    _record_revision(session, cue.cue_set, "update", {str(cue.id): before}, {str(cue.id): after})
    _renumber_cues(session, cue.cue_set_id)
    session.commit()
    session.refresh(cue)
    return cue


def split_cue(
    session: Session,
    cue: Cue,
    character_index: int | None,
    split_ms: int | None,
) -> None:
    character_index = character_index or len(cue.text) // 2
    while character_index < len(cue.text) and cue.text[character_index] not in {" ", "\n"}:
        character_index += 1
    if character_index >= len(cue.text):
        character_index = cue.text.rfind(" ")
    left = cue.text[:character_index].strip()
    right = cue.text[character_index:].strip()
    if not left or not right:
        raise ValueError("Cue text cannot be split at that position")
    split_ms = split_ms or cue.start_ms + (cue.end_ms - cue.start_ms) // 2
    if split_ms <= cue.start_ms or split_ms >= cue.end_ms:
        raise ValueError("Split time must fall inside the cue")

    before = cue_state(cue)
    second_id = uuid.uuid4()
    cue.end_ms = split_ms
    cue.text = left
    cue.warnings = []
    max_position = (
        session.scalar(select(func.max(Cue.position)).where(Cue.cue_set_id == cue.cue_set_id)) or 0
    )
    second = Cue(
        id=second_id,
        cue_set_id=cue.cue_set_id,
        position=max_position + 1,
        start_ms=split_ms,
        end_ms=before["end_ms"],
        text=right,
        confidence=cue.confidence,
        warnings=[],
    )
    session.add(second)
    session.flush()
    _record_revision(
        session,
        cue.cue_set,
        "split",
        {str(cue.id): before, str(second.id): None},
        {str(cue.id): cue_state(cue), str(second.id): cue_state(second)},
    )
    _renumber_cues(session, cue.cue_set_id)
    session.commit()


def merge_cue_with_next(session: Session, cue: Cue) -> None:
    following = session.scalar(
        select(Cue)
        .where(Cue.cue_set_id == cue.cue_set_id, Cue.position > cue.position)
        .order_by(Cue.position)
        .limit(1)
    )
    if following is None:
        raise ValueError("There is no following cue to merge")
    before = {str(cue.id): cue_state(cue), str(following.id): cue_state(following)}
    cue.end_ms = following.end_ms
    cue.text = f"{cue.text.rstrip()} {following.text.lstrip()}"
    cue.confidence = (
        min(score for score in (cue.confidence, following.confidence) if score is not None)
        if cue.confidence is not None or following.confidence is not None
        else None
    )
    cue.warnings = sorted(set([*cue.warnings, *following.warnings]))
    following_id = following.id
    session.delete(following)
    session.flush()
    _record_revision(
        session,
        cue.cue_set,
        "merge",
        before,
        {str(cue.id): cue_state(cue), str(following_id): None},
    )
    _renumber_cues(session, cue.cue_set_id)
    session.commit()


def _apply_revision_states(
    session: Session, cue_set: CueSet, states: dict[str, dict | None]
) -> None:
    ids = [uuid.UUID(cue_id) for cue_id in states]
    existing = {
        str(cue.id): cue for cue in session.scalars(select(Cue).where(Cue.id.in_(ids))).all()
    }
    max_position = (
        session.scalar(select(func.max(Cue.position)).where(Cue.cue_set_id == cue_set.id)) or 0
    )
    for cue_id, state in states.items():
        cue = existing.get(cue_id)
        if state is None:
            if cue:
                session.delete(cue)
            continue
        if cue is None:
            max_position += 1
            cue = Cue(id=uuid.UUID(cue_id), cue_set_id=cue_set.id, position=max_position)
            session.add(cue)
        cue.start_ms = state["start_ms"]
        cue.end_ms = state["end_ms"]
        cue.text = state["text"]
        cue.confidence = state["confidence"]
        cue.warnings = state["warnings"]
    session.flush()
    _renumber_cues(session, cue_set.id)


def move_revision_cursor(session: Session, cue_set: CueSet, direction: str) -> None:
    if direction == "undo":
        if cue_set.revision_cursor == 0:
            raise ValueError("Nothing to undo")
        revision = session.scalar(
            select(CueRevision).where(
                CueRevision.cue_set_id == cue_set.id,
                CueRevision.sequence == cue_set.revision_cursor,
            )
        )
        _apply_revision_states(session, cue_set, revision.payload["before"])
        cue_set.revision_cursor -= 1
    else:
        revision = session.scalar(
            select(CueRevision).where(
                CueRevision.cue_set_id == cue_set.id,
                CueRevision.sequence == cue_set.revision_cursor + 1,
            )
        )
        if revision is None:
            raise ValueError("Nothing to redo")
        _apply_revision_states(session, cue_set, revision.payload["after"])
        cue_set.revision_cursor += 1
    session.commit()


def upsert_artifact(session: Session, run_id: uuid.UUID, kind: str, path: Path) -> None:
    artifact = session.scalar(
        select(Artifact).where(Artifact.run_id == run_id, Artifact.kind == kind)
    )
    if artifact:
        artifact.path = str(path)
    else:
        session.add(Artifact(run_id=run_id, kind=kind, path=str(path)))
