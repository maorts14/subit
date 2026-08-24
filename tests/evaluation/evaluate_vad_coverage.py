import argparse
import json
from pathlib import Path

from faster_whisper.audio import decode_audio
from faster_whisper.vad import VadOptions, get_speech_timestamps

try:
    from tests.evaluation.evaluate_speech_coverage import coverage_from_intervals
except ModuleNotFoundError:
    from evaluate_speech_coverage import coverage_from_intervals  # type: ignore[no-redef]

SAMPLE_RATE = 16_000


def vad_intervals(
    audio_path: Path, threshold: float, min_silence_ms: int, speech_pad_ms: int
) -> list[tuple[int, int]]:
    audio = decode_audio(str(audio_path), sampling_rate=SAMPLE_RATE)
    timestamps = get_speech_timestamps(
        audio,
        VadOptions(
            threshold=threshold,
            max_speech_duration_s=30,
            min_silence_duration_ms=min_silence_ms,
            speech_pad_ms=speech_pad_ms,
        ),
        sampling_rate=SAMPLE_RATE,
    )
    return [
        (round(item["start"] * 1000 / SAMPLE_RATE), round(item["end"] * 1000 / SAMPLE_RATE))
        for item in timestamps
    ]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Measure Subit's current Silero VAD against AVA-Speech labels"
    )
    parser.add_argument("dataset_root", type=Path)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--min-silence-ms", type=int, default=160)
    parser.add_argument("--speech-pad-ms", type=int, default=400)
    parser.add_argument("--name", default="current")
    args = parser.parse_args()

    manifest = json.loads((args.dataset_root / "manifest.json").read_text(encoding="utf-8"))
    reports = {}
    for item in manifest:
        labels = json.loads(
            (args.dataset_root / item["speech_labels"]).read_text(encoding="utf-8")
        )
        report = coverage_from_intervals(
            labels,
            vad_intervals(
                args.dataset_root / item["video"],
                args.threshold,
                args.min_silence_ms,
                args.speech_pad_ms,
            ),
        )
        reports[item["name"]] = report
        print(f"{item['name']:24} VAD speech coverage {report['speech']['coverage_recall']:6.1%}")

    output = args.dataset_root / f"vad-coverage-{args.name}.json"
    output.write_text(
        json.dumps(
            {
                "vad": {
                    "threshold": args.threshold,
                    "min_silence_ms": args.min_silence_ms,
                    "speech_pad_ms": args.speech_pad_ms,
                    "max_speech_duration_s": 30,
                },
                "clips": reports,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Wrote {output}")


if __name__ == "__main__":
    main()
