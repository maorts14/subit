from faster_whisper.utils import download_model
from subit.config import get_settings


def main() -> None:
    settings = get_settings()
    settings.ensure_directories()
    print("Downloading Faster-whisper Large-v3 (several GB, cached after this run)...")
    download_model("large-v3", cache_dir=str(settings.model_dir))
    print("Downloading the English alignment model...")
    import whisperx

    model, _ = whisperx.load_align_model(
        language_code="en",
        device="cpu",
        model_dir=str(settings.model_dir),
    )
    del model
    print(f"Models are ready in {settings.model_dir}")


if __name__ == "__main__":
    main()
