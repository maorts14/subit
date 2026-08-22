import json
import logging
import threading
import uuid
from _thread import LockType
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from subit.config import Settings
from subit.cue_builder import AlignedWord, BuiltCue, CueRules, build_cues, render_srt
from subit.db import SessionLocal
from subit.media import extract_audio, extract_chunk
from subit.models import Cue, CueSet, ProcessingChunk, ProcessingRun, Project
from subit.repository import upsert_artifact
from subit.transcription import (
    AlignmentEngine,
    fallback_alignment,
    load_asr_model,
    release_model,
    transcribe_chunk,
)

logger = logging.getLogger(__name__)


class Cancelled(RuntimeError):
    pass


def _write_json(path: Path, payload: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _read_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


class PipelineRunner:
    def __init__(self, settings: Settings, gpu_lock: LockType | None = None):
        self.settings = settings
        self.gpu_lock = gpu_lock or threading.Lock()
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        self.settings.ensure_directories()
        with SessionLocal.begin() as session:
            session.execute(
                update(ProcessingRun)
                .where(ProcessingRun.status == "running")
                .values(
                    status="interrupted",
                    message="Application stopped during processing. Resume when ready.",
                )
            )
        self.thread = threading.Thread(target=self._loop, name="subit-processor", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.wake_event.set()
        if self.thread:
            self.thread.join(timeout=5)

    def wake(self) -> None:
        self.wake_event.set()

    def _loop(self) -> None:
        while not self.stop_event.is_set():
            run_id = self._next_run_id()
            if run_id is None:
                self.wake_event.wait(timeout=1)
                self.wake_event.clear()
                continue
            self._process_safely(run_id)

    def _next_run_id(self) -> uuid.UUID | None:
        with SessionLocal() as session:
            return session.scalar(
                select(ProcessingRun.id)
                .where(ProcessingRun.status == "queued")
                .order_by(ProcessingRun.created_at)
                .limit(1)
            )

    def _process_safely(self, run_id: uuid.UUID) -> None:
        try:
            with self.gpu_lock:
                self._process(run_id)
        except Cancelled:
            self._finish(run_id, "cancelled", "Processing cancelled at a safe checkpoint")
        except Exception as exc:
            logger.exception("Processing run %s failed", run_id)
            self._fail(run_id, str(exc))

    def _process(self, run_id: uuid.UUID) -> None:
        with SessionLocal.begin() as session:
            run = session.get(ProcessingRun, run_id)
            run.status = "running"
            run.started_at = run.started_at or datetime.now(UTC)
            run.error_message = None

        run_dir = (
            self.settings.data_dir
            / "projects"
            / str(self._project_id(run_id))
            / "runs"
            / str(run_id)
        )
        run_dir.mkdir(parents=True, exist_ok=True)
        audio_path = run_dir / "source.wav"

        self._checkpoint(run_id, "extracting", 0.03, "Extracting the selected English soundtrack")
        if not audio_path.is_file():
            project, config = self._project_and_config(run_id)
            extract_audio(
                project.source_path,
                config["audio_track_index"],
                audio_path,
                self.settings,
            )
            with SessionLocal.begin() as session:
                upsert_artifact(session, run_id, "extracted_audio", audio_path)
        self._check_cancelled(run_id)

        self._ensure_chunks(run_id)
        self._transcribe_chunks(run_id, audio_path, run_dir)
        self._check_cancelled(run_id)
        self._align_chunks(run_id, run_dir)
        self._check_cancelled(run_id)
        self._build_cue_set(run_id)
        self._export(run_id, run_dir)
        self._finish(run_id, "ready", "Subtitles are ready to review")

    def _project_id(self, run_id: uuid.UUID) -> uuid.UUID:
        with SessionLocal() as session:
            return session.scalar(
                select(ProcessingRun.project_id).where(ProcessingRun.id == run_id)
            )

    def _project_and_config(self, run_id: uuid.UUID) -> tuple[Project, dict]:
        with SessionLocal() as session:
            run = session.scalar(
                select(ProcessingRun)
                .where(ProcessingRun.id == run_id)
                .options(selectinload(ProcessingRun.project))
            )
            session.expunge(run.project)
            return run.project, run.config

    def _ensure_chunks(self, run_id: uuid.UUID) -> None:
        with SessionLocal.begin() as session:
            run = session.scalar(
                select(ProcessingRun)
                .where(ProcessingRun.id == run_id)
                .options(selectinload(ProcessingRun.project), selectinload(ProcessingRun.chunks))
            )
            if run.chunks:
                return
            chunk_ms = run.config["chunk_seconds"] * 1000
            start_ms = 0
            chunk_index = 0
            while start_ms < run.project.duration_ms:
                end_ms = min(start_ms + chunk_ms, run.project.duration_ms)
                session.add(
                    ProcessingChunk(
                        run_id=run.id,
                        chunk_index=chunk_index,
                        start_ms=start_ms,
                        end_ms=end_ms,
                    )
                )
                start_ms = end_ms
                chunk_index += 1

    def _transcribe_chunks(self, run_id: uuid.UUID, audio_path: Path, run_dir: Path) -> None:
        chunks = self._chunks(run_id)
        pending = [chunk for chunk in chunks if chunk.status == "pending"]
        if not pending:
            return

        config = self._run_config(run_id)
        self._checkpoint(run_id, "transcribing", 0.12, "Loading the transcription model")
        model, effective = load_asr_model(config, self.settings.model_dir)
        try:
            self._set_effective_model(run_id, effective)
            prompt = self._last_prompt(chunks)
            total = len(chunks)
            for chunk in pending:
                self._check_cancelled(run_id)
                chunk_audio = run_dir / "chunks" / f"{chunk.chunk_index:04}.wav"
                transcript_path = run_dir / "chunks" / f"{chunk.chunk_index:04}.transcript.json"
                if not chunk_audio.is_file():
                    extract_chunk(
                        audio_path,
                        chunk.start_ms,
                        chunk.end_ms,
                        chunk_audio,
                        self.settings,
                    )
                transcript = transcribe_chunk(model, chunk_audio, prompt)
                _write_json(transcript_path, transcript)
                prompt = " ".join(segment["text"] for segment in transcript["segments"])[-500:]
                with SessionLocal.begin() as session:
                    saved = session.get(ProcessingChunk, chunk.id)
                    saved.status = "transcribed"
                    saved.transcript_path = str(transcript_path)
                progress = 0.12 + 0.5 * ((chunk.chunk_index + 1) / total)
                self._checkpoint(
                    run_id,
                    "transcribing",
                    progress,
                    f"Transcribed chunk {chunk.chunk_index + 1} of {total}",
                )
        finally:
            release_model(model)

    def _align_chunks(self, run_id: uuid.UUID, run_dir: Path) -> None:
        chunks = self._chunks(run_id)
        pending = [chunk for chunk in chunks if chunk.status == "transcribed"]
        if not pending:
            return
        effective = self._run_config(run_id).get("effective_model", {})
        device = effective.get("device", "cpu")
        aligner = AlignmentEngine(
            device,
            self.settings.model_dir,
            self.settings.ffmpeg_path.parent,
        )
        alignment_unavailable = False
        total = len(chunks)
        try:
            for chunk in pending:
                self._check_cancelled(run_id)
                transcript = _read_json(chunk.transcript_path)
                chunk_audio = run_dir / "chunks" / f"{chunk.chunk_index:04}.wav"
                if alignment_unavailable:
                    aligned = fallback_alignment(transcript)
                else:
                    try:
                        aligned = aligner.align(chunk_audio, transcript)
                    except Exception as exc:
                        logger.warning("Alignment unavailable; using ASR timestamps: %s", exc)
                        alignment_unavailable = True
                        aligned = fallback_alignment(transcript)
                aligned_path = run_dir / "chunks" / f"{chunk.chunk_index:04}.aligned.json"
                _write_json(aligned_path, aligned)
                with SessionLocal.begin() as session:
                    saved = session.get(ProcessingChunk, chunk.id)
                    saved.status = "aligned"
                    saved.aligned_path = str(aligned_path)
                progress = 0.62 + 0.2 * ((chunk.chunk_index + 1) / total)
                self._checkpoint(
                    run_id,
                    "aligning",
                    progress,
                    f"Aligned chunk {chunk.chunk_index + 1} of {total}",
                )
        finally:
            aligner.close()

    def _build_cue_set(self, run_id: uuid.UUID) -> None:
        with SessionLocal() as session:
            existing = session.scalar(select(CueSet.id).where(CueSet.run_id == run_id))
        if existing:
            return

        self._checkpoint(run_id, "building_cues", 0.85, "Building readable subtitle cues")
        config = self._run_config(run_id)
        words = []
        for chunk in self._chunks(run_id):
            aligned = _read_json(chunk.aligned_path)
            fallback = aligned["alignment_fallback"]
            for word in aligned["words"]:
                if word.get("start") is None or word.get("end") is None:
                    continue
                words.append(
                    AlignedWord(
                        text=word.get("word", word.get("text", "")),
                        start_ms=chunk.start_ms + round(word["start"] * 1000),
                        end_ms=chunk.start_ms + round(word["end"] * 1000),
                        confidence=word.get("score", word.get("confidence")),
                        alignment_fallback=fallback,
                    )
                )
        rules = CueRules(
            max_line_length=config["max_line_length"],
            max_cue_characters=config["max_cue_characters"],
            min_duration_ms=config["min_duration_ms"],
            max_duration_ms=config["max_duration_ms"],
            max_reading_speed=config["max_reading_speed"],
        )
        built = build_cues(words, rules)
        if not built:
            raise RuntimeError("No English dialogue was detected")

        with SessionLocal.begin() as session:
            run = session.get(ProcessingRun, run_id)
            cue_set = CueSet(run_id=run_id)
            session.add(cue_set)
            session.flush()
            session.add_all(
                Cue(
                    cue_set_id=cue_set.id,
                    position=cue.position,
                    start_ms=cue.start_ms,
                    end_ms=cue.end_ms,
                    text=cue.text,
                    confidence=cue.confidence,
                    warnings=cue.warnings,
                )
                for cue in built
            )
            run.project.active_cue_set_id = cue_set.id

    def _export(self, run_id: uuid.UUID, run_dir: Path) -> None:
        self._checkpoint(run_id, "exporting", 0.94, "Writing SRT and diagnostic JSON")
        with SessionLocal() as session:
            run = session.scalar(
                select(ProcessingRun)
                .where(ProcessingRun.id == run_id)
                .options(
                    selectinload(ProcessingRun.project),
                    selectinload(ProcessingRun.cue_set).selectinload(CueSet.cues),
                )
            )
            cues = sorted(run.cue_set.cues, key=lambda cue: cue.position)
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
            stem = Path(run.project.source_path).stem
            srt_path = run_dir / f"{stem}-{str(run.id)[:8]}.srt"
            json_path = run_dir / f"{stem}-{str(run.id)[:8]}.json"
            srt_path.write_text(render_srt(built), encoding="utf-8", newline="")
            _write_json(
                json_path,
                {
                    "project_id": str(run.project_id),
                    "run_id": str(run.id),
                    "source_path": run.project.source_path,
                    "config": run.config,
                    "cues": [
                        {
                            "position": cue.position,
                            "start_ms": cue.start_ms,
                            "end_ms": cue.end_ms,
                            "text": cue.text,
                            "confidence": cue.confidence,
                            "warnings": cue.warnings,
                        }
                        for cue in built
                    ],
                },
            )
        with SessionLocal.begin() as session:
            upsert_artifact(session, run_id, "srt", srt_path)
            upsert_artifact(session, run_id, "diagnostic_json", json_path)

    def _chunks(self, run_id: uuid.UUID) -> list[ProcessingChunk]:
        with SessionLocal() as session:
            chunks = session.scalars(
                select(ProcessingChunk)
                .where(ProcessingChunk.run_id == run_id)
                .order_by(ProcessingChunk.chunk_index)
            ).all()
            for chunk in chunks:
                session.expunge(chunk)
            return list(chunks)

    def _run_config(self, run_id: uuid.UUID) -> dict:
        with SessionLocal() as session:
            return session.scalar(select(ProcessingRun.config).where(ProcessingRun.id == run_id))

    def _last_prompt(self, chunks: list[ProcessingChunk]) -> str | None:
        completed = [chunk for chunk in chunks if chunk.transcript_path]
        if not completed:
            return None
        transcript = _read_json(completed[-1].transcript_path)
        return " ".join(segment["text"] for segment in transcript["segments"])[-500:]

    def _set_effective_model(self, run_id: uuid.UUID, effective) -> None:
        with SessionLocal.begin() as session:
            run = session.get(ProcessingRun, run_id)
            run.config = {
                **run.config,
                "effective_model": {
                    "model": effective.model,
                    "device": effective.device,
                    "compute_type": effective.compute_type,
                    "fallback_reason": effective.fallback_reason,
                },
            }
            if effective.fallback_reason:
                run.message = f"Using fallback model {effective.model} on {effective.device}"

    def _check_cancelled(self, run_id: uuid.UUID) -> None:
        if self.stop_event.is_set():
            raise Cancelled()
        with SessionLocal() as session:
            if session.scalar(
                select(ProcessingRun.cancel_requested).where(ProcessingRun.id == run_id)
            ):
                raise Cancelled()

    def _checkpoint(self, run_id: uuid.UUID, stage: str, progress: float, message: str) -> None:
        with SessionLocal.begin() as session:
            run = session.get(ProcessingRun, run_id)
            run.stage = stage
            run.progress = progress
            run.message = message

    def _finish(self, run_id: uuid.UUID, status: str, message: str) -> None:
        with SessionLocal.begin() as session:
            run = session.get(ProcessingRun, run_id)
            run.status = status
            run.stage = status
            run.progress = 1.0 if status == "ready" else run.progress
            run.message = message
            run.completed_at = datetime.now(UTC)
            run.cancel_requested = False

    def _fail(self, run_id: uuid.UUID, error: str) -> None:
        with SessionLocal.begin() as session:
            run = session.get(ProcessingRun, run_id)
            run.status = "failed"
            run.message = "Processing failed. Inspect diagnostics, then retry."
            run.error_message = error
            run.completed_at = datetime.now(UTC)
