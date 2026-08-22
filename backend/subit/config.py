from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_prefix="SUBIT_",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8000
    database_url: str = "postgresql+psycopg://subit:subit@127.0.0.1:5432/subit"
    data_dir: Path = ROOT_DIR / ".data"
    model_dir: Path = ROOT_DIR / ".models"
    runtime_dir: Path = ROOT_DIR / ".runtime"
    model: str = "large-v3"
    device: str = "cuda"
    compute_type: str = "int8_float16"
    chunk_seconds: int = 600
    translation_provider: str = "translategemma"
    translation_model: str = "google/translategemma-4b-it"
    translation_batch_size: int = 40
    translation_context_cues: int = 4
    translation_max_batch_characters: int = 5000
    translation_max_new_tokens: int = 2048
    translation_retry_attempts: int = 3

    @property
    def ffmpeg_path(self) -> Path:
        return self.runtime_dir / "ffmpeg" / "bin" / "ffmpeg.exe"

    @property
    def ffprobe_path(self) -> Path:
        return self.runtime_dir / "ffmpeg" / "bin" / "ffprobe.exe"

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.model_dir.mkdir(parents=True, exist_ok=True)
        self.runtime_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
