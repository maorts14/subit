import uuid

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from subit.api import _cue_set_out
from subit.models import Base, Cue, CueSet
from subit.repository import move_revision_cursor, split_cue, update_cue


def session_with_cues() -> tuple[Session, CueSet]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = Session(engine, expire_on_commit=False)
    cue_set = CueSet(run_id=uuid.uuid4())
    session.add(cue_set)
    session.flush()
    session.add_all(
        [
            Cue(
                cue_set_id=cue_set.id,
                position=1,
                start_ms=0,
                end_ms=1500,
                text="First cue.",
                confidence=0.9,
                warnings=[],
            ),
            Cue(
                cue_set_id=cue_set.id,
                position=2,
                start_ms=1700,
                end_ms=3000,
                text="Second cue.",
                confidence=0.8,
                warnings=[],
            ),
        ]
    )
    session.commit()
    return session, cue_set


def ordered_cues(session: Session, cue_set: CueSet) -> list[Cue]:
    return list(
        session.scalars(
            select(Cue).where(Cue.cue_set_id == cue_set.id).order_by(Cue.position)
        ).all()
    )


def test_update_undo_and_redo() -> None:
    session, cue_set = session_with_cues()
    cue = ordered_cues(session, cue_set)[0]

    update_cue(session, cue, 100, 1400, "Edited cue.")
    move_revision_cursor(session, cue_set, "undo")
    assert ordered_cues(session, cue_set)[0].text == "First cue."

    move_revision_cursor(session, cue_set, "redo")
    assert ordered_cues(session, cue_set)[0].text == "Edited cue."


def test_split_and_undo_restore_original_cue() -> None:
    session, cue_set = session_with_cues()
    cue = ordered_cues(session, cue_set)[0]

    split_cue(session, cue, character_index=5, split_ms=750)
    assert [item.text for item in ordered_cues(session, cue_set)] == [
        "First",
        "cue.",
        "Second cue.",
    ]
    assert len(_cue_set_out(session, cue_set.id).cues) == 3

    move_revision_cursor(session, cue_set, "undo")
    assert len(_cue_set_out(session, cue_set.id).cues) == 2
    assert [item.text for item in ordered_cues(session, cue_set)] == [
        "First cue.",
        "Second cue.",
    ]
