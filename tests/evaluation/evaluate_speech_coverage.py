import argparse
import json
from collections import defaultdict
from pathlib import Path

try:
    from tests.evaluation.evaluate_srt import (
        intersection_duration,
        interval_duration,
        merge_intervals,
        parse_srt,
    )
except ModuleNotFoundError:
    from evaluate_srt import (  # type: ignore[no-redef]
        intersection_duration,
        interval_duration,
        merge_intervals,
        parse_srt,
    )

SPEECH_LABELS = ("CLEAN_SPEECH", "SPEECH_WITH_MUSIC", "SPEECH_WITH_NOISE")


def merge_time_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[list[int]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def interval_hits(
    reference: list[tuple[int, int]], actual: list[tuple[int, int]]
) -> int:
    return sum(intersection_duration([interval], actual) > 0 for interval in reference)


def coverage_from_intervals(labels: list[dict], actual: list[tuple[int, int]]) -> dict:
    intervals_by_label: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for item in labels:
        intervals_by_label[item["label"]].append((item["start_ms"], item["end_ms"]))

    actual = merge_time_intervals(actual)
    categories = {}
    for label in (*SPEECH_LABELS, "NO_SPEECH"):
        reference = merge_time_intervals(intervals_by_label[label])
        duration = interval_duration(reference)
        covered = intersection_duration(reference, actual)
        categories[label] = {
            "intervals": len(reference),
            "intervals_hit": interval_hits(reference, actual),
            "reference_ms": duration,
            "covered_ms": covered,
            "coverage": covered / duration if duration else None,
        }

    all_speech = merge_time_intervals(
        [interval for label in SPEECH_LABELS for interval in intervals_by_label[label]]
    )
    speech_duration = interval_duration(all_speech)
    speech_covered = intersection_duration(all_speech, actual)
    no_speech = categories["NO_SPEECH"]
    return {
        "speech": {
            "intervals": len(all_speech),
            "intervals_hit": interval_hits(all_speech, actual),
            "reference_ms": speech_duration,
            "covered_ms": speech_covered,
            "coverage_recall": speech_covered / speech_duration if speech_duration else None,
        },
        "no_speech_false_activity_rate": no_speech["coverage"],
        "categories": categories,
    }


def coverage_report(labels: list[dict], actual_srt: Path) -> dict:
    return coverage_from_intervals(labels, merge_intervals(parse_srt(actual_srt)))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Measure subtitle activity against AVA-Speech movie speech labels"
    )
    parser.add_argument("dataset_root", type=Path)
    args = parser.parse_args()

    manifest = json.loads((args.dataset_root / "manifest.json").read_text(encoding="utf-8"))
    reports = {}
    for item in manifest:
        report = coverage_report(
            json.loads((args.dataset_root / item["speech_labels"]).read_text(encoding="utf-8")),
            args.dataset_root / "results" / item["name"] / "actual.srt",
        )
        reports[item["name"]] = report
        print(f"{item['name']:24} speech coverage {report['speech']['coverage_recall']:6.1%}")
        for label in SPEECH_LABELS:
            category = report["categories"][label]
            if category["coverage"] is not None:
                print(f"  {label:22} {category['coverage']:6.1%}")

    output = args.dataset_root / "speech-coverage-report.json"
    output.write_text(json.dumps({"clips": reports}, indent=2), encoding="utf-8")
    print(f"Wrote {output}")


if __name__ == "__main__":
    main()
