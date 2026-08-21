import gc
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class EffectiveModel:
    model: str
    device: str
    compute_type: str
    fallback_reason: str | None


def load_asr_model(config: dict, model_dir: Path):
    from subit.gpu_runtime import configure_cuda_dlls

    configure_cuda_dlls()
    from faster_whisper import WhisperModel

    requested = (config["model"], config["device"], config["compute_type"])
    attempts = [requested]
    if requested[1] == "cuda":
        attempts.extend(
            [
                ("medium.en", "cuda", "int8_float16"),
                ("medium.en", "cpu", "int8"),
            ]
        )

    first_error = None
    for model_name, device, compute_type in dict.fromkeys(attempts):
        try:
            model = WhisperModel(
                model_name,
                device=device,
                compute_type=compute_type,
                download_root=str(model_dir),
            )
            fallback_reason = None
            if (model_name, device, compute_type) != requested:
                fallback_reason = first_error or "Requested model configuration was unavailable"
            return model, EffectiveModel(model_name, device, compute_type, fallback_reason)
        except Exception as exc:
            if first_error is None:
                first_error = str(exc)
    raise RuntimeError(first_error or "No transcription model configuration could be loaded")


def transcribe_chunk(model, audio_path: Path, prompt: str | None) -> dict:
    segments, info = model.transcribe(
        str(audio_path),
        language="en",
        task="transcribe",
        beam_size=5,
        vad_filter=True,
        word_timestamps=True,
        condition_on_previous_text=False,
        initial_prompt=prompt,
        hallucination_silence_threshold=2.0,
    )
    output_segments = []
    for segment in segments:
        words = [
            {
                "text": word.word,
                "start": word.start,
                "end": word.end,
                "confidence": word.probability,
            }
            for word in (segment.words or [])
            if word.start is not None and word.end is not None
        ]
        output_segments.append(
            {
                "start": segment.start,
                "end": segment.end,
                "text": segment.text.strip(),
                "avg_logprob": segment.avg_logprob,
                "no_speech_prob": segment.no_speech_prob,
                "words": words,
            }
        )
    return {
        "language": info.language,
        "language_probability": info.language_probability,
        "segments": output_segments,
    }


def release_model(model) -> None:
    del model
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass


class AlignmentEngine:
    def __init__(self, device: str, model_dir: Path, ffmpeg_dir: Path):
        import torch

        self.device = "cuda" if device == "cuda" and torch.cuda.is_available() else "cpu"
        self.model_dir = model_dir
        self.ffmpeg_dir = ffmpeg_dir
        self.model = None
        self.metadata = None

    def _load(self) -> None:
        import whisperx

        self.model, self.metadata = whisperx.load_align_model(
            language_code="en",
            device=self.device,
            model_dir=str(self.model_dir),
        )

    def align(self, audio_path: Path, transcript: dict) -> dict:
        import whisperx

        if self.model is None:
            self._load()
        os.environ["PATH"] = os.pathsep.join([str(self.ffmpeg_dir), os.environ.get("PATH", "")])
        audio = whisperx.load_audio(str(audio_path))
        result = whisperx.align(
            transcript["segments"],
            self.model,
            self.metadata,
            audio,
            self.device,
            return_char_alignments=False,
        )
        return {"words": result["word_segments"], "alignment_fallback": False}

    def close(self) -> None:
        self.model = None
        self.metadata = None
        gc.collect()


def fallback_alignment(transcript: dict) -> dict:
    words = []
    for segment in transcript["segments"]:
        words.extend(segment["words"])
    return {"words": words, "alignment_fallback": True}
