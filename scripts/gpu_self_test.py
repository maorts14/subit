import tempfile
import wave
from pathlib import Path

import numpy as np
from subit.config import get_settings
from subit.gpu_runtime import configure_cuda_dlls


def write_silence(path: Path) -> None:
    samples = np.zeros(16_000, dtype=np.int16)
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16_000)
        audio.writeframes(samples.tobytes())


def main() -> None:
    configure_cuda_dlls()
    from faster_whisper import WhisperModel

    settings = get_settings()
    with tempfile.TemporaryDirectory() as directory:
        sample = Path(directory) / "silence.wav"
        write_silence(sample)
        model = WhisperModel(
            "large-v3",
            device="cuda",
            compute_type="int8_float16",
            download_root=str(settings.model_dir),
        )
        segments, _ = model.transcribe(str(sample), language="en", vad_filter=True)
        list(segments)
    print("GPU inference self-test passed.")


if __name__ == "__main__":
    main()
