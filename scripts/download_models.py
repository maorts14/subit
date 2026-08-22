from faster_whisper.utils import download_model
from huggingface_hub import get_token, snapshot_download
from huggingface_hub.errors import HfHubHTTPError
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
    if get_token():
        print("Downloading TranslateGemma 4B (Gemma license acceptance required)...")
        try:
            snapshot_download(
                settings.translation_model,
                cache_dir=str(settings.model_dir),
            )
        except HfHubHTTPError as error:
            print(f"TranslateGemma access is not ready: {error}")
    else:
        print(
            "TranslateGemma was not downloaded because Hugging Face is not authenticated. "
            "Accept the Gemma license and run: .\\.venv\\Scripts\\hf.exe auth login"
        )
    print(f"Models are ready in {settings.model_dir}")


if __name__ == "__main__":
    main()
