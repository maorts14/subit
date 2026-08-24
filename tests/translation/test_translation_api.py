import threading
import uuid
from datetime import UTC, datetime

import subit.api as api_module
import subit.translation_runner as translation_runner_module
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from subit.api import router
from subit.config import Settings, get_settings
from subit.db import get_session
from subit.models import Base, Cue, CueSet, ProcessingRun, Project
from subit.translation_runner import TranslationRunner


def test_translation_api_starts_old_result_runs_worker_and_redownloads(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(api_module, "translation_model_accessible", lambda _: True)
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        model_dir=tmp_path / "models",
        runtime_dir=tmp_path / "runtime",
        translation_batch_size=2,
    )
    with sessions.begin() as session:
        project = Project(
            source_path="C:/Movies/open-test.mkv",
            display_name="open-test.mkv",
            source_size=10,
            source_modified_at=datetime.now(UTC),
            duration_ms=5000,
            container_format="matroska",
            settings={},
        )
        session.add(project)
        session.flush()
        processing = ProcessingRun(
            project_id=project.id, config={}, config_hash="hash", status="ready"
        )
        session.add(processing)
        session.flush()
        source = CueSet(run_id=processing.id, language="en")
        session.add(source)
        session.flush()
        session.add_all(
            [
                Cue(
                    cue_set_id=source.id,
                    position=1,
                    start_ms=100,
                    end_ms=900,
                    text="Hello",
                    confidence=0.9,
                    warnings=[],
                ),
                Cue(
                    cue_set_id=source.id,
                    position=2,
                    start_ms=1000,
                    end_ms=1800,
                    text="world",
                    confidence=0.8,
                    warnings=[],
                ),
            ]
        )
        source_id = source.id

    app = FastAPI()
    app.include_router(router)

    def session_dependency():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = session_dependency
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)

    response = client.post(
        f"/api/cue-sets/{source_id}/translations", json={"target_language": "he"}
    )
    assert response.status_code == 201
    run_id = uuid.UUID(response.json()["id"])

    class FakeLocalProvider:
        name = "fake"
        model_id = "fake/model"

        def translate(self, text: str, source_language: str, target_language: str) -> str:
            return text.replace("Hello", "שלום").replace("world", "עולם")

        def close(self) -> None:
            pass

    monkeypatch.setattr(translation_runner_module, "SessionLocal", sessions)
    TranslationRunner(
        settings,
        threading.Lock(),
        provider_factory=lambda _: FakeLocalProvider(),
    )._process(run_id)

    status = client.get(f"/api/translation-runs/{run_id}")
    assert status.status_code == 200
    assert status.json()["status"] == "ready"
    output_cue_set_id = uuid.UUID(status.json()["output_cue_set_id"])

    with sessions() as session:
        cue = session.scalar(
            select(Cue).where(Cue.cue_set_id == output_cue_set_id, Cue.position == 1)
        )
        cue_id = cue.id
    edit = client.patch(
        f"/api/cues/{cue_id}",
        json={"start_ms": 100, "end_ms": 900, "text": "שלום!"},
    )
    assert edit.status_code == 200

    export = client.get(f"/api/cue-sets/{output_cue_set_id}/export/srt")
    assert export.status_code == 200
    assert 'filename="open-test.he.srt"' in export.headers["content-disposition"]
    assert "שלום!" in export.text
    assert "עולם" in export.text
