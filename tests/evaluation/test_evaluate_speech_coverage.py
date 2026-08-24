import json
from pathlib import Path

from tests.evaluation.evaluate_speech_coverage import coverage_report
from tests.evaluation.evaluate_srt import SubtitleCue, render_srt


def test_reports_speech_coverage_by_difficulty_and_false_activity(tmp_path: Path) -> None:
    labels = [
        {"start_ms": 0, "end_ms": 1_000, "label": "CLEAN_SPEECH"},
        {"start_ms": 1_000, "end_ms": 2_000, "label": "SPEECH_WITH_MUSIC"},
        {"start_ms": 2_000, "end_ms": 3_000, "label": "SPEECH_WITH_NOISE"},
        {"start_ms": 3_000, "end_ms": 4_000, "label": "NO_SPEECH"},
    ]
    actual = tmp_path / "actual.srt"
    actual.write_text(
        render_srt(
            [
                SubtitleCue(100, 900, "clean"),
                SubtitleCue(1_500, 2_500, "hard"),
                SubtitleCue(3_200, 3_400, "false positive"),
            ]
        ),
        encoding="utf-8",
        newline="",
    )

    report = coverage_report(labels, actual)

    assert report["speech"]["coverage_recall"] == 1_800 / 3_000
    assert report["speech"]["intervals_hit"] == 1
    assert report["categories"]["SPEECH_WITH_NOISE"]["intervals_hit"] == 1
    assert report["categories"]["CLEAN_SPEECH"]["coverage"] == 0.8
    assert report["categories"]["SPEECH_WITH_MUSIC"]["coverage"] == 0.5
    assert report["categories"]["SPEECH_WITH_NOISE"]["coverage"] == 0.5
    assert report["no_speech_false_activity_rate"] == 0.2


def test_coverage_report_can_be_serialized_when_a_category_is_absent(tmp_path: Path) -> None:
    actual = tmp_path / "actual.srt"
    actual.write_text(
        render_srt([SubtitleCue(0, 500, "hello")]), encoding="utf-8", newline=""
    )

    report = coverage_report(
        [{"start_ms": 0, "end_ms": 1_000, "label": "CLEAN_SPEECH"}], actual
    )

    assert report["categories"]["SPEECH_WITH_MUSIC"]["coverage"] is None
    json.dumps(report)
