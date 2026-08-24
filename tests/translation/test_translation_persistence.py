import threading
from datetime import UTC, datetime

import subit.translation_runner as translation_runner_module
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from subit.config import Settings
from subit.models import (
    Base,
    Cue,
    CueSet,
    ProcessingRun,
    Project,
    TranslationBatch,
    TranslationRun,
)
from subit.repository import create_translation_run, update_cue
from subit.translation_runner import TranslationRunner


def make_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine, expire_on_commit=False)


def make_source(session: Session, cue_count: int = 5) -> CueSet:
    project = Project(
        source_path="C:/Movies/example.mkv",
        display_name="example.mkv",
        source_size=123,
        source_modified_at=datetime.now(UTC),
        duration_ms=10_000,
        container_format="matroska",
        settings={},
    )
    session.add(project)
    session.flush()
    processing = ProcessingRun(
        project_id=project.id,
        config={},
        config_hash="hash",
    )
    session.add(processing)
    session.flush()
    source = CueSet(run_id=processing.id, language="en", revision_cursor=3)
    session.add(source)
    session.flush()
    session.add_all(
        Cue(
            cue_set_id=source.id,
            position=position,
            start_ms=position * 1000,
            end_ms=position * 1000 + 800,
            text=f"English cue {position}",
            confidence=0.9,
            warnings=[],
        )
        for position in range(1, cue_count + 1)
    )
    session.commit()
    return source


def test_old_english_cue_set_starts_checkpointed_translation_immediately() -> None:
    session = make_session()
    source = make_source(session)
    settings = Settings(
        _env_file=None,
        translation_batch_size=2,
        translation_context_cues=1,
        translation_max_batch_characters=5000,
    )

    run = create_translation_run(session, source, "he", settings)
    batches = list(
        session.scalars(
            select(TranslationBatch)
            .where(TranslationBatch.run_id == run.id)
            .order_by(TranslationBatch.batch_index)
        ).all()
    )

    assert run.source_revision == 3
    assert run.total_cues == 5
    assert run.output_cue_set.language == "he"
    assert len(batches) == 3
    assert [cue["position"] for cue in batches[1].input_payload["context_before"]] == [2]
    assert [cue["position"] for cue in batches[1].input_payload["context_after"]] == [5]

    source_first = session.scalar(select(Cue).where(Cue.cue_set_id == source.id, Cue.position == 1))
    source_first.text = "Edited after translation started"
    assert batches[0].input_payload["cues"][0]["text"] == "English cue 1"


def test_manual_fix_clears_translation_warning_and_run_warning_state() -> None:
    session = make_session()
    source = make_source(session, cue_count=1)
    settings = Settings(_env_file=None, translation_batch_size=1)
    run = create_translation_run(session, source, "he", settings)
    source_cue = session.scalar(select(Cue).where(Cue.cue_set_id == source.id))
    translated = Cue(
        cue_set_id=run.output_cue_set_id,
        source_cue_id=source_cue.id,
        position=1,
        start_ms=1000,
        end_ms=1800,
        text=source_cue.text,
        confidence=0.9,
        warnings=["translation_failed"],
    )
    session.add(translated)
    batch = session.scalar(select(TranslationBatch).where(TranslationBatch.run_id == run.id))
    batch.status = "completed_with_warnings"
    batch.failed_cues = 1
    run.status = "ready_with_warnings"
    run.stage = "ready_with_warnings"
    run.failed_cues = 1
    session.commit()

    update_cue(session, translated, 1000, 1800, "תרגום שתוקן ידנית")

    assert session.get(TranslationRun, run.id).status == "ready"
    assert session.get(TranslationRun, run.id).failed_cues == 0
    assert session.get(TranslationBatch, batch.id).failed_cues == 0


def test_runner_completes_saved_cue_set_with_fake_local_provider(monkeypatch) -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(translation_runner_module, "SessionLocal", test_session_factory)
    with test_session_factory() as session:
        source = make_source(session, cue_count=3)
        settings = Settings(_env_file=None, translation_batch_size=2)
        run = create_translation_run(session, source, "he", settings)
        run_id = run.id

    class FakeLocalProvider:
        name = "fake"
        model_id = "fake/model"

        def translate(self, text: str, source_language: str, target_language: str) -> str:
            return text.replace("English cue", "כתובית")

        def close(self) -> None:
            pass

    runner = TranslationRunner(
        settings,
        threading.Lock(),
        provider_factory=lambda _: FakeLocalProvider(),
    )
    runner._process(run_id)

    with test_session_factory() as session:
        completed = session.get(TranslationRun, run_id)
        translated = list(
            session.scalars(
                select(Cue)
                .where(Cue.cue_set_id == completed.output_cue_set_id)
                .order_by(Cue.position)
            ).all()
        )
        assert completed.status == "ready"
        assert [cue.text for cue in translated] == ["כתובית 1", "כתובית 2", "כתובית 3"]
        assert [cue.start_ms for cue in translated] == [1000, 2000, 3000]
        assert all(cue.source_cue_id for cue in translated)
