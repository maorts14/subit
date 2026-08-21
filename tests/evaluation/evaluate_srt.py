import argparse
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SubtitleCue:
    start_ms: int
    end_ms: int
    text: str


def parse_timestamp(value: str) -> int:
    hours, minutes, rest = value.replace(".", ",").split(":")
    seconds, milliseconds = rest.split(",")
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(milliseconds)


def format_timestamp(milliseconds: int) -> str:
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


def parse_srt(path: Path) -> list[SubtitleCue]:
    blocks = re.split(r"\r?\n\s*\r?\n", path.read_text(encoding="utf-8-sig").strip())
    cues = []
    for block in blocks:
        lines = block.splitlines()
        timing_index = next(index for index, line in enumerate(lines) if " --> " in line)
        start, end = lines[timing_index].split(" --> ")
        cues.append(
            SubtitleCue(
                start_ms=parse_timestamp(start),
                end_ms=parse_timestamp(end),
                text=" ".join(lines[timing_index + 1 :]),
            )
        )
    return cues


def render_srt(cues: list[SubtitleCue]) -> str:
    return "\r\n".join(
        f"{index}\r\n{format_timestamp(cue.start_ms)} --> "
        f"{format_timestamp(cue.end_ms)}\r\n{cue.text}\r\n"
        for index, cue in enumerate(cues, start=1)
    )


def words(cues: list[SubtitleCue]) -> list[str]:
    text = " ".join(cue.text for cue in cues).lower()
    text = re.sub(r"<[^>]+>", " ", text)
    return re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)?", text)


def edit_distance(reference: list[str], hypothesis: list[str]) -> int:
    previous = list(range(len(hypothesis) + 1))
    for reference_index, reference_word in enumerate(reference, start=1):
        current = [reference_index]
        for hypothesis_index, hypothesis_word in enumerate(hypothesis, start=1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[hypothesis_index] + 1,
                    previous[hypothesis_index - 1] + (reference_word != hypothesis_word),
                )
            )
        previous = current
    return previous[-1]


def merge_intervals(cues: list[SubtitleCue]) -> list[tuple[int, int]]:
    merged: list[list[int]] = []
    for cue in sorted(cues, key=lambda item: item.start_ms):
        if merged and cue.start_ms <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], cue.end_ms)
        else:
            merged.append([cue.start_ms, cue.end_ms])
    return [(start, end) for start, end in merged]


def interval_duration(intervals: list[tuple[int, int]]) -> int:
    return sum(end - start for start, end in intervals)


def intersection_duration(left: list[tuple[int, int]], right: list[tuple[int, int]]) -> int:
    total = 0
    left_index = right_index = 0
    while left_index < len(left) and right_index < len(right):
        start = max(left[left_index][0], right[right_index][0])
        end = min(left[left_index][1], right[right_index][1])
        total += max(0, end - start)
        if left[left_index][1] < right[right_index][1]:
            left_index += 1
        else:
            right_index += 1
    return total


def evaluate(expected_path: Path, actual_path: Path, diagnostics_path: Path | None) -> dict:
    expected = parse_srt(expected_path)
    actual = parse_srt(actual_path)
    reference_words = words(expected)
    hypothesis_words = words(actual)
    edits = edit_distance(reference_words, hypothesis_words)
    reference_intervals = merge_intervals(expected)
    actual_intervals = merge_intervals(actual)
    reference_duration = interval_duration(reference_intervals)
    actual_duration = interval_duration(actual_intervals)
    intersection = intersection_duration(reference_intervals, actual_intervals)
    union = reference_duration + actual_duration - intersection
    result = {
        "reference_words": len(reference_words),
        "hypothesis_words": len(hypothesis_words),
        "word_errors": edits,
        "wer": edits / len(reference_words),
        "reference_cues": len(expected),
        "actual_cues": len(actual),
        "reference_active_ms": reference_duration,
        "actual_active_ms": actual_duration,
        "intersection_ms": intersection,
        "timing_precision": intersection / actual_duration if actual_duration else 0,
        "timing_recall": intersection / reference_duration if reference_duration else 0,
        "timing_iou": intersection / union if union else 0,
        "overlapping_actual_cues": sum(
            cue.start_ms < previous.end_ms for previous, cue in zip(actual, actual[1:])
        ),
    }
    if diagnostics_path:
        diagnostics = json.loads(diagnostics_path.read_text(encoding="utf-8"))
        result["warnings"] = dict(
            Counter(warning for cue in diagnostics["cues"] for warning in cue["warnings"])
        )
    return result


def summarize(reports: dict[str, dict]) -> dict:
    reference_words = sum(report["reference_words"] for report in reports.values())
    word_errors = sum(report["word_errors"] for report in reports.values())
    reference_duration = sum(report["reference_active_ms"] for report in reports.values())
    actual_duration = sum(report["actual_active_ms"] for report in reports.values())
    intersection = sum(report["intersection_ms"] for report in reports.values())
    union = reference_duration + actual_duration - intersection
    warnings = Counter()
    for report in reports.values():
        warnings.update(report.get("warnings", {}))
    return {
        "clips": len(reports),
        "reference_words": reference_words,
        "word_errors": word_errors,
        "wer": word_errors / reference_words if reference_words else 0,
        "timing_precision": intersection / actual_duration if actual_duration else 0,
        "timing_recall": intersection / reference_duration if reference_duration else 0,
        "timing_iou": intersection / union if union else 0,
        "overlapping_actual_cues": sum(
            report["overlapping_actual_cues"] for report in reports.values()
        ),
        "warnings": dict(warnings),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Subit exports with reference SRT files")
    parser.add_argument("dataset_root", type=Path)
    args = parser.parse_args()
    results_root = args.dataset_root / "results"
    reports = {}
    for clip_root in sorted((args.dataset_root / "clips").iterdir()):
        result_root = results_root / clip_root.name
        reports[clip_root.name] = evaluate(
            clip_root / "expected.srt",
            result_root / "actual.srt",
            result_root / "actual.json",
        )
    summary = summarize(reports)
    payload = {"summary": summary, "clips": reports}
    (args.dataset_root / "evaluation-report.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    for name, report in reports.items():
        print(
            f"{name:24} WER {report['wer']:6.1%}  "
            f"timing IoU {report['timing_iou']:6.1%}  warnings {report['warnings']}"
        )
    print(
        f"{'ALL CLIPS':24} WER {summary['wer']:6.1%}  "
        f"timing IoU {summary['timing_iou']:6.1%}  warnings {summary['warnings']}"
    )


if __name__ == "__main__":
    main()
