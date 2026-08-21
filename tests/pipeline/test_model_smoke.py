import os
import subprocess
from pathlib import Path

import pytest
from subit.config import get_settings
from subit.cue_builder import AlignedWord, build_cues
from subit.transcription import load_asr_model, release_model, transcribe_chunk

pytestmark = pytest.mark.model


@pytest.mark.skipif(
    os.environ.get("SUBIT_RUN_MODEL_TESTS") != "1",
    reason="Set SUBIT_RUN_MODEL_TESTS=1 to run the local model smoke test",
)
def test_generated_speech_reaches_cue_builder(tmp_path: Path) -> None:
    sample = tmp_path / "spoken-test.wav"
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$voice.SetOutputToWaveFile('{sample}'); "
        "$voice.Speak('Subit creates accurate subtitles from a movie.'); "
        "$voice.Dispose()"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr

    settings = get_settings()
    model, effective = load_asr_model(
        {"model": "large-v3", "device": "cuda", "compute_type": "int8_float16"},
        settings.model_dir,
    )
    try:
        transcript = transcribe_chunk(model, sample, None)
    finally:
        release_model(model)

    recognized = " ".join(segment["text"] for segment in transcript["segments"]).lower()
    assert "subtitle" in recognized
    assert effective.model in {"large-v3", "medium.en"}
    words = [
        AlignedWord(
            text=word["text"],
            start_ms=round(word["start"] * 1000),
            end_ms=round(word["end"] * 1000),
            confidence=word["confidence"],
            alignment_fallback=True,
        )
        for segment in transcript["segments"]
        for word in segment["words"]
    ]
    assert build_cues(words)
