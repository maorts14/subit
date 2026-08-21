import argparse
import json
import subprocess
from pathlib import Path

from evaluate_srt import SubtitleCue, parse_srt, render_srt

CLIPS = [
    ("tos-opening", "tears-of-steel-720p.mov", "tears-of-steel.en.srt", 21_500, 20_600),
    ("tos-control-room", "tears-of-steel-720p.mov", "tears-of-steel.en.srt", 188_000, 62_000),
    ("tos-climax", "tears-of-steel-720p.mov", "tears-of-steel.en.srt", 312_000, 100_000),
    (
        "sintel-dialogue",
        "sintel-archive/Sintel.2010.720p.mkv",
        "sintel.en.srt",
        104_000,
        55_000,
    ),
    (
        "sintel-dragonlands",
        "sintel-archive/Sintel.2010.720p.mkv",
        "sintel.en.srt",
        443_000,
        23_000,
    ),
]

SOURCES = {
    "tos": {
        "title": "Tears of Steel",
        "video_url": "https://download.blender.org/demo/movies/ToS/tears_of_steel_720p.mov",
        "subtitle_url": "https://download.blender.org/demo/movies/ToS/subtitles/TOS-en.srt",
        "license": "CC BY 3.0",
        "license_url": "https://mango.blender.org/about/",
    },
    "sintel": {
        "title": "Sintel",
        "video_url": "https://download.blender.org/demo/movies/Sintel.2010.720p.mkv.zip",
        "subtitle_url": "https://durian.blender.org/wp-content/content/subtitles/sintel_en.srt",
        "license": "CC BY 3.0",
        "license_url": "https://durian.blender.org/about/",
    },
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the small Blender open-movie test set")
    parser.add_argument("source_root", type=Path)
    parser.add_argument("output_root", type=Path)
    parser.add_argument("ffmpeg", type=Path)
    args = parser.parse_args()
    args.output_root.mkdir(parents=True, exist_ok=True)
    manifest = []
    for name, source_name, subtitle_name, start_ms, duration_ms in CLIPS:
        clip_root = args.output_root / name
        clip_root.mkdir(parents=True, exist_ok=True)
        source = args.source_root / source_name
        output = clip_root / f"{name}.mp4"
        subprocess.run(
            [
                str(args.ffmpeg),
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                f"{start_ms / 1000:.3f}",
                "-t",
                f"{duration_ms / 1000:.3f}",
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
                "27",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-metadata:s:a:0",
                "language=eng",
                "-movflags",
                "+faststart",
                str(output),
            ],
            check=True,
        )
        end_ms = start_ms + duration_ms
        expected = [
            SubtitleCue(cue.start_ms - start_ms, cue.end_ms - start_ms, cue.text)
            for cue in parse_srt(args.source_root / subtitle_name)
            if cue.start_ms >= start_ms and cue.end_ms <= end_ms
        ]
        (clip_root / "expected.srt").write_text(render_srt(expected), encoding="utf-8", newline="")
        manifest.append(
            {
                "name": name,
                "source": SOURCES["sintel" if name.startswith("sintel") else "tos"],
                "video": str(output.relative_to(args.output_root.parent)),
                "expected": str((clip_root / "expected.srt").relative_to(args.output_root.parent)),
                "source_start_ms": start_ms,
                "duration_ms": duration_ms,
            }
        )
    (args.output_root.parent / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
