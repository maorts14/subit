from pathlib import Path

from tests.evaluation.evaluate_srt import (
    SubtitleCue,
    edit_distance,
    parse_srt,
    render_srt,
    summarize,
)


def test_srt_round_trip_and_word_edit_distance(tmp_path: Path) -> None:
    path = tmp_path / "sample.srt"
    cues = [SubtitleCue(100, 900, "Hello world."), SubtitleCue(1200, 1800, "Ready now?")]
    path.write_text(render_srt(cues), encoding="utf-8", newline="")

    assert parse_srt(path) == cues
    assert edit_distance(["hello", "world"], ["hello", "brave", "world"]) == 1


def test_summary_uses_word_and_timing_totals() -> None:
    reports = {
        "one": {
            "reference_words": 10,
            "word_errors": 1,
            "reference_active_ms": 1_000,
            "actual_active_ms": 800,
            "intersection_ms": 700,
            "overlapping_actual_cues": 0,
            "warnings": {"low_confidence": 2},
        },
        "two": {
            "reference_words": 20,
            "word_errors": 5,
            "reference_active_ms": 2_000,
            "actual_active_ms": 1_500,
            "intersection_ms": 1_200,
            "overlapping_actual_cues": 1,
            "warnings": {"low_confidence": 1, "fast_reading": 2},
        },
    }

    result = summarize(reports)

    assert result["wer"] == 0.2
    assert result["timing_precision"] == 1_900 / 2_300
    assert result["timing_recall"] == 1_900 / 3_000
    assert result["overlapping_actual_cues"] == 1
    assert result["warnings"] == {"low_confidence": 3, "fast_reading": 2}
