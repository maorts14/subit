import argparse
import csv
import json
import subprocess
from pathlib import Path

CLIP_START_SECONDS = 900.0
CLIP_DURATION_SECONDS = 900.0
DEFAULT_VIDEO_ID = "zC5Fh2tTS1U"


def source_filename(source_root: Path, video_id: str) -> str:
    names = (source_root / "ava_speech_file_names_v1.txt").read_text(encoding="utf-8").splitlines()
    matches = [name for name in names if Path(name).stem == video_id]
    if len(matches) != 1:
        raise ValueError(f"Expected one AVA source filename for {video_id}, found {len(matches)}")
    return matches[0]


def shifted_labels(labels_path: Path, video_id: str) -> list[dict]:
    labels = []
    with labels_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        for row_video_id, start, end, label in reader:
            if row_video_id != video_id:
                continue
            labels.append(
                {
                    "start_ms": round((float(start) - CLIP_START_SECONDS) * 1000),
                    "end_ms": round((float(end) - CLIP_START_SECONDS) * 1000),
                    "label": label,
                }
            )
    if not labels:
        raise ValueError(f"AVA-Speech has no labels for {video_id}")
    return labels


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare one AVA-Speech movie coverage clip")
    parser.add_argument("source_root", type=Path)
    parser.add_argument("output_root", type=Path)
    parser.add_argument("ffmpeg", type=Path)
    parser.add_argument("--video-id", default=DEFAULT_VIDEO_ID)
    args = parser.parse_args()

    filename = source_filename(args.source_root, args.video_id)
    source = args.source_root / filename
    if not source.is_file():
        raise FileNotFoundError(
            f"Download https://s3.amazonaws.com/ava-dataset/trainval/{filename} to {source}"
        )

    name = f"ava-{args.video_id}"
    clip_root = args.output_root / "clips" / name
    clip_root.mkdir(parents=True, exist_ok=True)
    output = clip_root / f"{name}.mp4"
    subprocess.run(
        [
            str(args.ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            str(CLIP_START_SECONDS),
            "-t",
            str(CLIP_DURATION_SECONDS),
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-vf",
            "scale=960:-2",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "28",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-metadata:s:a:0",
            "language=eng",
            "-movflags",
            "+faststart",
            str(output),
        ],
        check=True,
    )

    labels_path = clip_root / "speech-labels.json"
    labels_path.write_text(
        json.dumps(
            shifted_labels(args.source_root / "ava_speech_labels_v1.csv", args.video_id),
            indent=2,
        ),
        encoding="utf-8",
    )
    manifest = [
        {
            "name": name,
            "video": str(output.relative_to(args.output_root)),
            "speech_labels": str(labels_path.relative_to(args.output_root)),
            "source_start_ms": round(CLIP_START_SECONDS * 1000),
            "duration_ms": round(CLIP_DURATION_SECONDS * 1000),
            "source": {
                "title": "AVA-Speech",
                "video_id": args.video_id,
                "dataset_url": "https://sites.research.google/gr/ava/download/",
                "license": "CC BY 4.0",
            },
        }
    ]
    (args.output_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
