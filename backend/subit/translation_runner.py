import gc
import logging
import threading
import uuid
from _thread import LockType
from datetime import UTC, datetime

from sqlalchemy import select, update

from subit.config import Settings
from subit.db import SessionLocal
from subit.models import Cue, TranslationBatch, TranslationRun
from subit.translation import (
    ProviderFactory,
    TranslatedCue,
    load_translation_provider,
    translate_payload,
)

logger = logging.getLogger(__name__)


class TranslationCancelled(RuntimeError):
    pass


def _failed_results(payload: dict) -> list[TranslatedCue]:
    return [
        TranslatedCue(
            source_id=cue["id"],
            position=cue["position"],
            start_ms=cue["start_ms"],
            end_ms=cue["end_ms"],
            text=cue["text"],
            confidence=cue["confidence"],
            warnings=["translation_failed"],
        )
        for cue in payload["cues"]
    ]


def _clear_cuda_cache() -> None:
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass


def _is_out_of_memory(error: Exception) -> bool:
    description = f"{type(error).__name__}: {error}".lower()
    return "outofmemory" in description or "out of memory" in description


def translation_completion_status(failed_cues: int, total_cues: int) -> str:
    if failed_cues / total_cues >= 0.05:
        return "failed"
    if failed_cues:
        return "ready_with_warnings"
    return "ready"


def translate_with_retries(
    provider, payload: dict, retry_attempts: int
) -> tuple[list[TranslatedCue], int, str | None]:
    last_error: Exception | None = None
    for attempt in range(1, retry_attempts + 1):
        try:
            return translate_payload(provider, payload), attempt, None
        except Exception as error:
            last_error = error
            if _is_out_of_memory(error) and len(payload["cues"]) > 1:
                _clear_cuda_cache()
                midpoint = len(payload["cues"]) // 2
                left = {**payload, "cues": payload["cues"][:midpoint]}
                right = {**payload, "cues": payload["cues"][midpoint:]}
                left_results, left_attempts, left_error = translate_with_retries(
                    provider, left, retry_attempts
                )
                right_results, right_attempts, right_error = translate_with_retries(
                    provider, right, retry_attempts
                )
                errors = "; ".join(error for error in (left_error, right_error) if error)
                return (
                    left_results + right_results,
                    max(left_attempts, right_attempts),
                    errors or None,
                )
            _clear_cuda_cache()
    return _failed_results(payload), retry_attempts, str(last_error)


class TranslationRunner:
    def __init__(
        self,
        settings: Settings,
        gpu_lock: LockType,
        provider_factory: ProviderFactory = load_translation_provider,
    ):
        self.settings = settings
        self.gpu_lock = gpu_lock
        self.provider_factory = provider_factory
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        with SessionLocal.begin() as session:
            session.execute(
                update(TranslationRun)
                .where(TranslationRun.status == "running")
                .values(
                    status="interrupted",
                    message="Application stopped during translation. Resume when ready.",
                )
            )
        self.thread = threading.Thread(target=self._loop, name="subit-translator", daemon=True)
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
                select(TranslationRun.id)
                .where(TranslationRun.status == "queued")
                .order_by(TranslationRun.created_at)
                .limit(1)
            )

    def _process_safely(self, run_id: uuid.UUID) -> None:
        try:
            with self.gpu_lock:
                self._process(run_id)
        except TranslationCancelled:
            self._finish(run_id, "cancelled", "Translation cancelled at a batch checkpoint")
        except Exception as error:
            logger.exception("Translation run %s failed", run_id)
            self._fail(run_id, str(error))

    def _process(self, run_id: uuid.UUID) -> None:
        with SessionLocal.begin() as session:
            run = session.get(TranslationRun, run_id)
            run.status = "running"
            run.stage = "loading_model"
            run.started_at = run.started_at or datetime.now(UTC)
            run.error_message = None
            run.message = "Loading the local translation model"

        provider = self.provider_factory(self.settings)
        try:
            batch_ids = self._pending_batch_ids(run_id)
            total_batches = self._batch_count(run_id)
            for batch_id in batch_ids:
                self._check_cancelled(run_id)
                with SessionLocal() as session:
                    batch = session.get(TranslationBatch, batch_id)
                    payload = batch.input_payload
                    batch_index = batch.batch_index
                results, attempts, error = translate_with_retries(
                    provider,
                    payload,
                    self.settings.translation_retry_attempts,
                )
                self._save_batch(run_id, batch_id, results, attempts, error)
                progress = (batch_index + 1) / total_batches
                self._checkpoint(
                    run_id,
                    progress,
                    f"Translated batch {batch_index + 1} of {total_batches}",
                )
        finally:
            provider.close()

        with SessionLocal() as session:
            run = session.get(TranslationRun, run_id)
            failed_cues = run.failed_cues
            total_cues = run.total_cues
        failure_rate = failed_cues / total_cues
        completion_status = translation_completion_status(failed_cues, total_cues)
        if completion_status == "failed":
            self._fail(
                run_id,
                f"{failed_cues} of {total_cues} cues failed translation ({failure_rate:.1%})",
            )
        elif completion_status == "ready_with_warnings":
            self._finish(
                run_id,
                "ready_with_warnings",
                f"Translation ready with {failed_cues} cue warning(s)",
            )
        else:
            self._finish(run_id, "ready", "Hebrew subtitles are ready to review")

    def _pending_batch_ids(self, run_id: uuid.UUID) -> list[uuid.UUID]:
        with SessionLocal() as session:
            return list(
                session.scalars(
                    select(TranslationBatch.id)
                    .where(
                        TranslationBatch.run_id == run_id,
                        TranslationBatch.status.in_({"pending", "failed"}),
                    )
                    .order_by(TranslationBatch.batch_index)
                ).all()
            )

    def _batch_count(self, run_id: uuid.UUID) -> int:
        with SessionLocal() as session:
            return len(
                session.scalars(
                    select(TranslationBatch.id).where(TranslationBatch.run_id == run_id)
                ).all()
            )

    def _save_batch(
        self,
        run_id: uuid.UUID,
        batch_id: uuid.UUID,
        results: list[TranslatedCue],
        attempts: int,
        error: str | None,
    ) -> None:
        with SessionLocal.begin() as session:
            run = session.get(TranslationRun, run_id)
            batch = session.get(TranslationBatch, batch_id)
            existing = {
                cue.position: cue
                for cue in session.scalars(
                    select(Cue).where(
                        Cue.cue_set_id == run.output_cue_set_id,
                        Cue.position.between(batch.start_position, batch.end_position),
                    )
                ).all()
            }
            for translated in results:
                cue = existing.get(translated.position)
                if cue is None:
                    cue = Cue(
                        cue_set_id=run.output_cue_set_id,
                        source_cue_id=uuid.UUID(translated.source_id),
                        position=translated.position,
                    )
                    session.add(cue)
                cue.start_ms = translated.start_ms
                cue.end_ms = translated.end_ms
                cue.text = translated.text
                cue.confidence = translated.confidence
                cue.warnings = translated.warnings
            batch.attempts += attempts
            batch.failed_cues = sum("translation_failed" in cue.warnings for cue in results)
            batch.status = "completed_with_warnings" if batch.failed_cues else "completed"
            batch.output_payload = {
                "cues": [
                    {
                        "source_id": cue.source_id,
                        "position": cue.position,
                        "start_ms": cue.start_ms,
                        "end_ms": cue.end_ms,
                        "text": cue.text,
                        "warnings": cue.warnings,
                    }
                    for cue in results
                ]
            }
            batch.error_message = error
            batch.completed_at = datetime.now(UTC)
            run.failed_cues = sum(
                saved.failed_cues
                for saved in session.scalars(
                    select(TranslationBatch).where(TranslationBatch.run_id == run_id)
                ).all()
            )

    def _check_cancelled(self, run_id: uuid.UUID) -> None:
        if self.stop_event.is_set():
            raise TranslationCancelled()
        with SessionLocal() as session:
            if session.scalar(
                select(TranslationRun.cancel_requested).where(TranslationRun.id == run_id)
            ):
                raise TranslationCancelled()

    def _checkpoint(self, run_id: uuid.UUID, progress: float, message: str) -> None:
        with SessionLocal.begin() as session:
            run = session.get(TranslationRun, run_id)
            run.stage = "translating"
            run.progress = progress
            run.message = message

    def _finish(self, run_id: uuid.UUID, status: str, message: str) -> None:
        with SessionLocal.begin() as session:
            run = session.get(TranslationRun, run_id)
            run.status = status
            run.stage = status
            run.progress = 1.0 if status in {"ready", "ready_with_warnings"} else run.progress
            run.message = message
            run.completed_at = datetime.now(UTC)
            run.cancel_requested = False

    def _fail(self, run_id: uuid.UUID, error: str) -> None:
        with SessionLocal.begin() as session:
            run = session.get(TranslationRun, run_id)
            run.status = "failed"
            run.stage = "failed"
            run.message = "Translation failed. Retry the affected batches when ready."
            run.error_message = error
            run.completed_at = datetime.now(UTC)
            run.cancel_requested = False
