import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from subit.config import Settings

SUPPORTED_EXTENSIONS = {".mp4", ".mkv"}


class MediaError(RuntimeError):
    pass


@dataclass(frozen=True)
class ProbedTrack:
    stream_index: int
    codec_name: str
    language: str | None
    title: str | None
    channels: int | None
    channel_layout: str | None
    is_default: bool
    is_commentary: bool


@dataclass(frozen=True)
class ProbedMedia:
    path: Path
    size: int
    modified_at: datetime
    duration_ms: int
    container_format: str
    tracks: list[ProbedTrack]


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=False, capture_output=True, text=True, encoding="utf-8")


def probe_media(source_path: str, settings: Settings) -> ProbedMedia:
    path = Path(source_path).expanduser().resolve()
    if not path.is_file():
        raise MediaError("Movie file does not exist")
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise MediaError("Only MP4 and MKV files are supported")
    if not settings.ffprobe_path.is_file():
        raise MediaError("FFprobe is missing. Run setup.ps1 first")

    result = _run(
        [
            str(settings.ffprobe_path),
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ]
    )
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFprobe could not read the movie")

    payload = json.loads(result.stdout)
    format_payload = payload["format"]
    duration_ms = round(float(format_payload["duration"]) * 1000)
    tracks = []
    for stream in payload["streams"]:
        if stream["codec_type"] != "audio":
            continue
        tags = stream.get("tags", {})
        title = tags.get("title")
        language = tags.get("language")
        tracks.append(
            ProbedTrack(
                stream_index=stream["index"],
                codec_name=stream["codec_name"],
                language=language.lower() if language else None,
                title=title,
                channels=stream.get("channels"),
                channel_layout=stream.get("channel_layout"),
                is_default=stream.get("disposition", {}).get("default") == 1,
                is_commentary=bool(title and "commentary" in title.lower()),
            )
        )
    if not tracks:
        raise MediaError("The movie contains no audio tracks")

    stat = path.stat()
    return ProbedMedia(
        path=path,
        size=stat.st_size,
        modified_at=datetime.fromtimestamp(stat.st_mtime, UTC),
        duration_ms=duration_ms,
        container_format=format_payload["format_name"],
        tracks=tracks,
    )


def preferred_track_index(tracks: list[ProbedTrack]) -> int:
    english = [
        track for track in tracks if track.language in {"eng", "en"} and not track.is_commentary
    ]
    candidates = english or [track for track in tracks if not track.is_commentary] or tracks
    default = next((track for track in candidates if track.is_default), None)
    return (default or candidates[0]).stream_index


def extract_audio(
    source_path: str,
    stream_index: int,
    destination: Path,
    settings: Settings,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = _run(
        [
            str(settings.ffmpeg_path),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            source_path,
            "-map",
            f"0:{stream_index}",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(destination),
        ]
    )
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg could not extract the selected track")


def extract_chunk(
    audio_path: Path,
    start_ms: int,
    end_ms: int,
    destination: Path,
    settings: Settings,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = _run(
        [
            str(settings.ffmpeg_path),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{start_ms / 1000:.3f}",
            "-t",
            f"{(end_ms - start_ms) / 1000:.3f}",
            "-i",
            str(audio_path),
            "-c:a",
            "pcm_s16le",
            str(destination),
        ]
    )
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg could not create an audio chunk")
