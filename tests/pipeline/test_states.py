from subit.states import can_cancel, can_resume


def test_only_active_runs_can_be_cancelled() -> None:
    assert can_cancel("queued")
    assert can_cancel("running")
    assert not can_cancel("ready")
    assert not can_cancel("failed")


def test_only_stopped_incomplete_runs_can_resume() -> None:
    assert can_resume("failed")
    assert can_resume("interrupted")
    assert can_resume("cancelled")
    assert not can_resume("running")
    assert not can_resume("ready")
