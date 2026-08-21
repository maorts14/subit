import json
import shutil
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from subit.config import Settings, get_settings
from subit.cue_builder import BuiltCue, render_srt
from subit.db import get_session
from subit.media import MediaError, probe_media
from subit.models import Cue, CueRevision, CueSet, ProcessingRun, Project
from subit.repository import (
    create_run,
    get_project,
    list_projects,
    merge_cue_with_next,
    move_revision_cursor,
    project_out,
    split_cue,
    update_cue,
    upsert_artifact,
    upsert_project,
)
from subit.schemas import (
    CueOut,
    CueSetOut,
    CueSplit,
    CueUpdate,
    DeleteProject,
    ProjectCreate,
    ProjectOut,
    RunCreate,
    RunOut,
    SystemStatus,
)
from subit.states import can_resume

router = APIRouter(prefix="/api")


def _run_out(run: ProcessingRun) -> RunOut:
    output = RunOut.model_validate(run)
    output.cue_set_id = run.cue_set.id if run.cue_set else None
    return output


def _cue_set(session: Session, cue_set_id: uuid.UUID) -> CueSet:
    cue_set = session.scalar(
        select(CueSet)
        .where(CueSet.id == cue_set_id)
        .options(selectinload(CueSet.cues))
        .execution_options(populate_existing=True)
    )
    if cue_set is None:
        raise HTTPException(status_code=404, detail="Cue set not found")
    return cue_set


def _cue_set_out(session: Session, cue_set_id: uuid.UUID) -> CueSetOut:
    cue_set = _cue_set(session, cue_set_id)
    latest_sequence = (
        session.scalar(
            select(func.max(CueRevision.sequence)).where(CueRevision.cue_set_id == cue_set.id)
        )
        or 0
    )
    return CueSetOut(
        id=cue_set.id,
        run_id=cue_set.run_id,
        revision_cursor=cue_set.revision_cursor,
        can_undo=cue_set.revision_cursor > 0,
        can_redo=cue_set.revision_cursor < latest_sequence,
        cues=[
            CueOut.model_validate(cue)
            for cue in sorted(cue_set.cues, key=lambda item: item.position)
        ],
    )


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/system", response_model=SystemStatus)
def system_status(settings: Settings = Depends(get_settings)) -> SystemStatus:
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
            check=False,
            capture_output=True,
            text=True,
        )
        gpu = result.stdout.strip() if result.returncode == 0 else None
    except FileNotFoundError:
        gpu = None
    return SystemStatus(
        ffmpeg_ready=settings.ffmpeg_path.is_file(),
        ffprobe_ready=settings.ffprobe_path.is_file(),
        gpu=gpu,
        model_dir=str(settings.model_dir),
    )


@router.get("/projects", response_model=list[ProjectOut])
def projects(session: Session = Depends(get_session)) -> list[ProjectOut]:
    return list_projects(session)


@router.post("/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_or_refresh_project(
    request: ProjectCreate,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ProjectOut:
    try:
        media = probe_media(request.source_path, settings)
        project = upsert_project(session, media)
        return project_out(project)
    except (MediaError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/projects/{project_id}", response_model=ProjectOut)
def project(project_id: uuid.UUID, session: Session = Depends(get_session)) -> ProjectOut:
    saved = get_project(session, project_id)
    if saved is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project_out(saved)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: uuid.UUID,
    request: DeleteProject,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if request.confirm_source_path != project.source_path:
        raise HTTPException(status_code=400, detail="Source path confirmation does not match")
    active = session.scalar(
        select(func.count())
        .select_from(ProcessingRun)
        .where(
            ProcessingRun.project_id == project.id,
            ProcessingRun.status.in_({"queued", "running"}),
        )
    )
    if active:
        raise HTTPException(status_code=409, detail="Cancel active processing before deletion")

    project_root = (settings.data_dir / "projects").resolve()
    generated_path = (project_root / str(project.id)).resolve()
    if not generated_path.is_relative_to(project_root):
        raise HTTPException(status_code=500, detail="Generated data path escaped its root")
    session.delete(project)
    session.commit()
    if generated_path.is_dir():
        shutil.rmtree(generated_path)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/projects/{project_id}/runs", response_model=RunOut, status_code=201)
def start_run(
    project_id: uuid.UUID,
    request: RunCreate,
    response: Response,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> RunOut:
    project = get_project(session, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        run = create_run(session, project, request, settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    response.headers["X-Subit-Wake-Processor"] = "1"
    return _run_out(run)


@router.get("/runs/{run_id}", response_model=RunOut)
def run(run_id: uuid.UUID, session: Session = Depends(get_session)) -> RunOut:
    saved = session.scalar(
        select(ProcessingRun)
        .where(ProcessingRun.id == run_id)
        .options(selectinload(ProcessingRun.cue_set))
    )
    if saved is None:
        raise HTTPException(status_code=404, detail="Processing run not found")
    return _run_out(saved)


@router.post("/runs/{run_id}/cancel", response_model=RunOut)
def cancel_run(run_id: uuid.UUID, session: Session = Depends(get_session)) -> RunOut:
    saved = session.get(ProcessingRun, run_id)
    if saved is None:
        raise HTTPException(status_code=404, detail="Processing run not found")
    if saved.status == "queued":
        saved.status = "cancelled"
        saved.stage = "cancelled"
        saved.message = "Cancelled before processing started"
        saved.completed_at = datetime.now(UTC)
    elif saved.status == "running":
        saved.cancel_requested = True
        saved.message = "Cancellation requested; finishing the current checkpoint"
    else:
        raise HTTPException(status_code=409, detail="This run is not active")
    session.commit()
    session.refresh(saved)
    return _run_out(saved)


@router.post("/runs/{run_id}/resume", response_model=RunOut)
def resume_run(run_id: uuid.UUID, session: Session = Depends(get_session)) -> RunOut:
    saved = session.scalar(
        select(ProcessingRun)
        .where(ProcessingRun.id == run_id)
        .options(selectinload(ProcessingRun.project))
    )
    if saved is None:
        raise HTTPException(status_code=404, detail="Processing run not found")
    if not can_resume(saved.status):
        raise HTTPException(status_code=409, detail="This run cannot be resumed")
    path = Path(saved.project.source_path)
    if not path.is_file() or path.stat().st_size != saved.config["source_size"]:
        raise HTTPException(status_code=409, detail="Source movie changed or is unavailable")
    saved.status = "queued"
    saved.stage = "queued"
    saved.message = "Queued to resume from the last safe checkpoint"
    saved.error_message = None
    saved.cancel_requested = False
    saved.completed_at = None
    session.commit()
    session.refresh(saved)
    return _run_out(saved)


@router.get("/cue-sets/{cue_set_id}", response_model=CueSetOut)
def cue_set(cue_set_id: uuid.UUID, session: Session = Depends(get_session)) -> CueSetOut:
    return _cue_set_out(session, cue_set_id)


@router.patch("/cues/{cue_id}", response_model=CueSetOut)
def patch_cue(
    cue_id: uuid.UUID,
    request: CueUpdate,
    session: Session = Depends(get_session),
) -> CueSetOut:
    cue = session.scalar(select(Cue).where(Cue.id == cue_id).options(selectinload(Cue.cue_set)))
    if cue is None:
        raise HTTPException(status_code=404, detail="Cue not found")
    cue_set_id = cue.cue_set_id
    try:
        update_cue(session, cue, request.start_ms, request.end_ms, request.text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _cue_set_out(session, cue_set_id)


@router.post("/cues/{cue_id}/split", response_model=CueSetOut)
def split(
    cue_id: uuid.UUID,
    request: CueSplit,
    session: Session = Depends(get_session),
) -> CueSetOut:
    cue = session.scalar(select(Cue).where(Cue.id == cue_id).options(selectinload(Cue.cue_set)))
    if cue is None:
        raise HTTPException(status_code=404, detail="Cue not found")
    cue_set_id = cue.cue_set_id
    try:
        split_cue(session, cue, request.character_index, request.split_ms)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _cue_set_out(session, cue_set_id)


@router.post("/cues/{cue_id}/merge-next", response_model=CueSetOut)
def merge(cue_id: uuid.UUID, session: Session = Depends(get_session)) -> CueSetOut:
    cue = session.scalar(select(Cue).where(Cue.id == cue_id).options(selectinload(Cue.cue_set)))
    if cue is None:
        raise HTTPException(status_code=404, detail="Cue not found")
    cue_set_id = cue.cue_set_id
    try:
        merge_cue_with_next(session, cue)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _cue_set_out(session, cue_set_id)


@router.post("/cue-sets/{cue_set_id}/undo", response_model=CueSetOut)
def undo(cue_set_id: uuid.UUID, session: Session = Depends(get_session)) -> CueSetOut:
    cue_set = _cue_set(session, cue_set_id)
    try:
        move_revision_cursor(session, cue_set, "undo")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _cue_set_out(session, cue_set_id)


@router.post("/cue-sets/{cue_set_id}/redo", response_model=CueSetOut)
def redo(cue_set_id: uuid.UUID, session: Session = Depends(get_session)) -> CueSetOut:
    cue_set = _cue_set(session, cue_set_id)
    try:
        move_revision_cursor(session, cue_set, "redo")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _cue_set_out(session, cue_set_id)


def _fresh_export(
    session: Session,
    run: ProcessingRun,
    kind: str,
    settings: Settings,
) -> Path:
    cues = sorted(run.cue_set.cues, key=lambda cue: cue.position)
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    export_dir = (
        settings.data_dir / "projects" / str(run.project_id) / "runs" / str(run.id) / "exports"
    )
    export_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(run.project.source_path).stem
    destination = export_dir / f"{stem}-{timestamp}.{kind}"
    if kind == "srt":
        built = [
            BuiltCue(
                position=cue.position,
                start_ms=cue.start_ms,
                end_ms=cue.end_ms,
                text=cue.text,
                confidence=cue.confidence,
                warnings=cue.warnings,
            )
            for cue in cues
        ]
        destination.write_text(render_srt(built), encoding="utf-8", newline="")
    else:
        destination.write_text(
            json.dumps(
                {
                    "project_id": str(run.project_id),
                    "run_id": str(run.id),
                    "source_path": run.project.source_path,
                    "config": run.config,
                    "cues": [CueOut.model_validate(cue).model_dump(mode="json") for cue in cues],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    upsert_artifact(session, run.id, f"latest_{kind}", destination)
    session.commit()
    return destination


@router.get("/runs/{run_id}/export/{kind}")
def export(
    run_id: uuid.UUID,
    kind: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    if kind not in {"srt", "json"}:
        raise HTTPException(status_code=404, detail="Export format not found")
    run = session.scalar(
        select(ProcessingRun)
        .where(ProcessingRun.id == run_id)
        .options(
            selectinload(ProcessingRun.project),
            selectinload(ProcessingRun.cue_set).selectinload(CueSet.cues),
        )
    )
    if run is None or run.cue_set is None:
        raise HTTPException(status_code=404, detail="Subtitles are not ready")
    path = _fresh_export(session, run, kind, settings)
    media_type = "application/x-subrip" if kind == "srt" else "application/json"
    return FileResponse(path, media_type=media_type, filename=path.name)
